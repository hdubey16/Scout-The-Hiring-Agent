"""Analysis nodes: deterministic stats, Send-based skill extraction, merge, outlook.

Shape::

    compute_stats --fan_out_batches--> analyze_batch x N (parallel, via Send)
                                            |  (results appended to batch_results)
                                            v
                                       merge_skills --> assess_outlook

Only ``analyze_batch`` and one step of ``merge_skills`` call the LLM, and
only for language work (reading skills from text, spotting synonyms).
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send

from scout import config, prompts
from scout.analysis.demand import compute_market_stats
from scout.analysis.outlook import compute_outlook
from scout.analysis.skills import accept_merges, canonicalise, count_skills, unaliased
from scout.llm import structured_call
from scout.progress import emit
from scout.routing import can_broaden
from scout.schemas import BatchSkills, Posting, SkillMerges
from scout.state import LLM_OFF_ROLE, AgentState, BatchInput

DESC_CHARS = 600  # Adzuna descriptions are ~500 chars already; hard cap for safety


def _relevant(state: AgentState) -> list[Posting]:
    return [p for p in state.get("postings", []) if p.relevant]


def _stats_for(state: AgentState, relevant: list[Posting]):
    request = state["request"]
    return compute_market_stats(
        all_postings=state.get("postings", []),
        relevant=relevant,
        total_fetched=state.get("total_fetched", 0),
        market_counts=state.get("market_counts", {}),
        country=(request.country_code or "").lower(),
        requested_currency=request.currency,
    )


def compute_stats(state: AgentState) -> dict[str, Any]:
    """Compute demand and pay statistics. Pure Python, no LLM.

    Reads: postings (relevant only), total_fetched, market_counts, request.
    Writes: stats, assumptions.
    Why: numbers must be reproducible and traceable to postings.csv.
    """
    relevant = _relevant(state)
    stats, assumptions = _stats_for(state, relevant)
    batches = -(-len(relevant) // max(1, config.BATCH_SIZE))
    if batches:
        emit(f"Analysing {batches} batch(es) in parallel", batches_total=batches)
    return {"stats": stats, "assumptions": assumptions}


def fan_out_batches(state: AgentState) -> list[Send] | str:
    """Conditional edge: one ``Send`` per batch of BATCH_SIZE relevant postings.

    Each task gets only compact text (id, title, company, description), so a
    single LLM call never sees more than one batch: this is what keeps the
    >200-postings case inside the context window. With nothing to analyse we
    skip straight to merge_skills.
    """
    # After a broadening round, only postings the LLM has not read yet are sent.
    seen = {it.posting_id for br in state.get("batch_results", []) for it in br.items}
    relevant = [p for p in _relevant(state) if p.id not in seen]
    if not relevant:
        return "merge_skills"
    role = state["request"].role
    size = max(1, config.BATCH_SIZE)
    sends = []
    for i in range(0, len(relevant), size):
        # Short local ids ("p0".."p49"): long Adzuna ids got mangled by the model in
        # real runs. analyze_batch maps them back via id_map.
        chunk = relevant[i : i + size]
        batch = [
            {
                "id": f"p{j}",
                "title": p.title,
                "company": p.company,
                "description": p.description[:DESC_CHARS],
            }
            for j, p in enumerate(chunk)
        ]
        id_map = {f"p{j}": p.id for j, p in enumerate(chunk)}
        sends.append(
            Send(
                "analyze_batch",
                BatchInput(batch_index=i // size, batch=batch, role=role, id_map=id_map),
            )
        )
    return sends


def analyze_batch(payload: BatchInput) -> dict[str, Any]:
    """Extract skills for one batch (runs in parallel with other batches).

    Reads: its private Send payload (batch_index, batch, role), not the full state.
    Writes: batch_results (appended via operator.add), errors.
    Why: unknown ids are dropped and missing ids logged, so the LLM can never
    inject a posting that does not exist. A failed batch yields an empty
    result instead of crashing the run.
    """
    idx = payload["batch_index"]
    ids = [p["id"] for p in payload["batch"]]
    result = structured_call(
        BatchSkills,
        [
            SystemMessage(prompts.EXTRACT_SYSTEM.format(role=payload["role"])),
            HumanMessage(json.dumps({"batch_index": idx, "postings": payload["batch"]})),
        ],
        "extract",
    )
    errors = list(result.errors)
    if result.value is None:
        errors.append(f"analyze_batch {idx}: extraction failed after retries; batch skipped.")
        return {"batch_results": [BatchSkills(batch_index=idx, items=[])], "errors": errors}

    known = set(ids)
    id_map = payload.get("id_map") or {i: i for i in ids}
    items, seen = [], set()
    for item in result.value.items:
        if item.posting_id in known and item.posting_id not in seen:
            seen.add(item.posting_id)
            items.append(item.model_copy(update={"posting_id": id_map[item.posting_id]}))
    unknown = len(result.value.items) - len(items)
    missing = known - seen
    if unknown:
        errors.append(f"analyze_batch {idx}: dropped {unknown} items with unknown/duplicate ids.")
    if missing:
        errors.append(f"analyze_batch {idx}: no skills returned for {len(missing)} postings.")
    emit(f"Batch {idx + 1} analysed: {len(items)} postings", batch_index=idx)
    return {"batch_results": [BatchSkills(batch_index=idx, items=items)], "errors": errors}


def merge_skills(state: AgentState) -> dict[str, Any]:
    """Merge batch outputs into canonical skill counts (runs once, after all batches).

    Reads: batch_results, postings, stats. Writes: skills, and if the LLM
    flagged postings as off-role: postings (relevance updated), relevant_count,
    stats (recomputed so denominators stay consistent), assumptions, errors.
    """
    items = [it for br in state.get("batch_results", []) for it in br.items]
    per_posting = {it.posting_id: it.skills for it in items}
    off_role = {it.posting_id for it in items if not it.is_relevant}
    errors: list[str] = []
    update: dict[str, Any] = {}

    relevant = _relevant(state)
    if off_role:
        changed = [
            p.model_copy(update={"relevant": False, "relevance_reason": LLM_OFF_ROLE})
            for p in relevant
            if p.id in off_role
        ]
        relevant = [p for p in relevant if p.id not in off_role]
        stats, _ = _stats_for(state, relevant)
        notes = [
            f"{len(changed)} postings matched the title filter but the LLM judged them a "
            "different role; they were excluded from all statistics."
        ]
        # Only call it thin when no retry is left; otherwise route_after_analysis broadens.
        if len(relevant) < config.MIN_RELEVANT and not can_broaden(
            {**state, "relevant_count": len(relevant)}
        ):
            notes.append(
                f"Evidence is thin: only {len(relevant)} relevant postings remain after the "
                f"LLM relevance check (target minimum {config.MIN_RELEVANT}); findings are low "
                "confidence."
            )
        update |= {
            "postings": changed,
            "relevant_count": len(relevant),
            "stats": stats,
            "assumptions": notes,
        }

    llm_map: dict[str, str] = {}
    candidates = unaliased(per_posting, config.MAX_SKILLS_FOR_LLM_CANON)
    if len(candidates) > 1:
        result = structured_call(
            SkillMerges,
            [SystemMessage(prompts.CANON_SYSTEM), HumanMessage(json.dumps(candidates))],
            "extract",
        )
        errors += result.errors
        if result.value:
            llm_map, rejected = accept_merges(result.value, candidates)
            errors += rejected

    canon, variants = canonicalise(per_posting, llm_map)
    skills = count_skills(canon, variants, {p.id for p in relevant}, len(relevant))
    raw = {s.strip().lower() for ss in per_posting.values() for s in ss if s.strip()}
    distinct = {s for ss in canon.values() for s in ss}
    emit(f"Merged {len(raw)} raw skills into {len(distinct)}")
    relevant_ids = {p.id for p in relevant}
    posting_skills = {pid: sorted(s) for pid, s in canon.items() if pid in relevant_ids}
    return update | {"skills": skills, "posting_skills": posting_skills, "errors": errors}


def assess_outlook(state: AgentState) -> dict[str, Any]:
    """Apply the deterministic hiring-outlook rule.

    Reads: stats, skills, broaden_log, location_broadened. Writes: outlook_signals.
    """
    signals = compute_outlook(
        state["stats"],
        state.get("skills", []),
        broadening_required=bool(state.get("broaden_log")),
        location_broadened=state.get("location_broadened", False),
    )
    return {"outlook_signals": signals}
