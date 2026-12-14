"""Fetching: the tool-calling agent, the artifact collector, and broadening.

Loop shape::

    fetch_agent --(tool calls?)--> tools (ToolNode) --> fetch_agent ...
         |no tool calls
         v
    collect_postings --route_after_fetch--> broaden --> fetch_agent
                                       \\--> compute_stats

The model chooses queries (which variant, which page, when to stop). Python
enforces the budget, owns the relevance filter and decides when to broaden.
"""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from pydantic import BaseModel, Field

from scout import config, prompts
from scout.analysis.relevance import is_relevant, key_tokens
from scout.llm import get_fallback_model, get_model, structured_call
from scout.progress import emit
from scout.routing import country_supported, last_round_all_failed
from scout.schemas import Posting, SearchPlan
from scout.state import LLM_OFF_ROLE, AgentState, dedupe_postings
from scout.tools.adzuna import search_jobs


# --------------------------------------------------------------------------- helpers
def _round_artifacts(messages: list) -> list[dict]:
    return [
        m.artifact for m in messages if isinstance(m, ToolMessage) and isinstance(m.artifact, dict)
    ]


def _calls_used(messages: list) -> int:
    return sum(len(m.tool_calls) for m in messages if isinstance(m, AIMessage))


def _seed_calls(plan: SearchPlan) -> list[dict]:
    """One page-1 search per title variant; used only if the model cannot act."""
    return [
        {
            "name": "search_jobs",
            "id": f"seed_{uuid.uuid4().hex[:8]}",
            "args": {
                "what": v,
                "where": plan.where or None,
                "country": plan.country,
                "page": 1,
                "max_days_old": plan.max_days_old,
                "title_only": plan.title_only,
                "distance_km": plan.distance_km,
            },
        }
        for v in plan.title_variants
    ]


# --------------------------------------------------------------------------- fetch_agent
def fetch_agent(state: AgentState) -> dict[str, Any]:
    """One step of the tool-calling search agent.

    Reads: search_plan, messages (this round), postings, fetch_attempts, request.
    Writes: messages (append the model's reply, possibly with tool calls), errors.
    Why: the model decides which queries and pages are worth spending the
    rate-limited API budget on; Python only caps the budget and stops early.
    """
    plan = state["search_plan"]
    messages = list(state.get("messages", []))
    attempt = state.get("fetch_attempts", 0) + 1
    calls_used = _calls_used(messages)
    budget = config.MAX_TOOL_CALLS_PER_ROUND
    preamble = [] if messages else [HumanMessage(f"Start search round {attempt}.")]

    if not country_supported(state):
        note = f"Country '{plan.country}' is not supported by Adzuna; no search was run."
        return {"messages": [*preamble, AIMessage(note)]}

    collected = len(
        {p.id for p in state.get("postings", [])}
        | {p["id"] for a in _round_artifacts(messages) for p in a.get("postings", [])}
    )
    if calls_used >= budget or collected >= plan.target_postings:
        reason = "tool-call budget used" if calls_used >= budget else "target reached"
        return {"messages": [*preamble, AIMessage(f"Stopping search round: {reason}.")]}

    system = prompts.FETCH_SYSTEM.format(
        variants=plan.title_variants,
        where=plan.where or "(whole country)",
        location_variants=plan.location_variants or "none",
        country=plan.country,
        max_days_old=plan.max_days_old,
        title_only=plan.title_only,
        distance_km=plan.distance_km,
        target=plan.target_postings,
        attempt=attempt,
        max_attempts=config.MAX_FETCH_ATTEMPTS,
        round_note=(state.get("broaden_log") or [""])[-1],
        calls_used=calls_used,
        call_budget=budget,
        collected=collected,
    )
    errors: list[str] = []
    ai: AIMessage | None = None
    try:
        runnable = get_model("agent").bind_tools([search_jobs])
        fallback = get_fallback_model("agent")
        if fallback is not None:
            # with_fallbacks: if the primary *raises* (outage, rate limit), the same
            # input goes to the fallback model. Right tool here because this call
            # returns free-form tool calls, not a schema we can re-validate.
            runnable = runnable.with_fallbacks([fallback.bind_tools([search_jobs])])
        ai = runnable.invoke([SystemMessage(system), *messages, *preamble])
    except Exception as exc:
        errors.append(f"fetch_agent model error: {exc!r}"[:400])

    if ai is None or (calls_used == 0 and not getattr(ai, "tool_calls", None)):
        errors.append(
            "fetch_agent: model did not issue searches; ran one page-1 search per plan variant."
        )
        ai = AIMessage("Seeded searches from the plan.", tool_calls=_seed_calls(plan))

    remaining = budget - calls_used
    if len(ai.tool_calls) > remaining:
        # model_copy keeps provider metadata (e.g. Gemini thought signatures) intact.
        ai = ai.model_copy(update={"tool_calls": ai.tool_calls[:remaining]})
        errors.append(f"fetch_agent: trimmed tool calls to the remaining budget ({remaining}).")
    return {"messages": [*preamble, ai], "errors": errors}


# --------------------------------------------------------------------------- collect
def collect_postings(state: AgentState) -> dict[str, Any]:
    """Move tool artifacts into state, dedupe, and apply the relevance filter.

    Reads: messages (this round's ToolMessages), postings, search_plan, request.
    Writes: postings (via dedupe reducer), total_fetched, market_counts,
    relevant_count, fetch_attempts, errors, assumptions.
    Why: keeps posting records out of the model's context and makes the
    "enough evidence?" decision deterministic.
    """
    plan = state["search_plan"]
    request = state["request"]
    messages = state.get("messages", [])
    errors: list[str] = []
    new: list[Posting] = []
    counts: dict[str, int] = {}
    fetched = 0
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue
        art = msg.artifact if isinstance(msg.artifact, dict) else None
        if art is None:
            if getattr(msg, "status", "") == "error":
                errors.append(f"search_jobs failed: {str(msg.content)[:200]}")
            continue
        q = art.get("query", {})
        if art.get("error"):
            errors.append(f"search_jobs {q.get('what')!r} p{q.get('page')}: {art['error']}")
        if art.get("skipped"):
            errors.append(
                f"search_jobs {q.get('what')!r} p{q.get('page')}: skipped {art['skipped']} "
                "malformed records"
            )
        rows = [Posting.model_validate(p) for p in art.get("postings", [])]
        fetched += len(rows)
        new += rows
        if art.get("count") is not None:
            counts[f"{q.get('what')}|{q.get('where')}"] = int(art["count"])

    merged = dedupe_postings(state.get("postings", []), new)
    flagged = []
    for p in merged:
        if p.relevance_reason == LLM_OFF_ROLE:  # the LLM already read it: keep its verdict
            flagged.append(p)
            continue
        ok, why = is_relevant(p, plan, request.seniority)
        flagged.append(p.model_copy(update={"relevant": ok, "relevance_reason": why}))
    relevant = sum(p.relevant for p in flagged)
    attempts = state.get("fetch_attempts", 0) + 1
    emit(f"Round {attempts}: {relevant} relevant of {len(flagged)} unique postings")

    assumptions: list[str] = []
    stopping = (
        attempts >= config.MAX_FETCH_ATTEMPTS
        or not country_supported(state)
        or last_round_all_failed(state)
    )
    if relevant < config.MIN_RELEVANT and stopping:
        assumptions.append(
            f"Evidence is thin: only {relevant} relevant postings after {attempts} fetch "
            f"round(s) (target minimum {config.MIN_RELEVANT}); findings are low confidence."
        )
    return {
        "postings": flagged,
        "total_fetched": state.get("total_fetched", 0) + fetched,
        "market_counts": counts,
        "relevant_count": relevant,
        "fetch_attempts": attempts,
        "errors": errors,
        "assumptions": assumptions,
    }


# --------------------------------------------------------------------------- broaden
class TitleSynonyms(BaseModel):
    """Extra job titles that mean the same job."""

    titles: list[str] = Field(
        default_factory=list, max_length=4, description="Up to 4 synonym job titles."
    )


def _parent_region(postings: list[Posting], where: str) -> str | None:
    """Most common region one level above ``where`` in Adzuna's own area data."""
    target = where.lower()
    regions: Counter[str] = Counter()
    for p in postings:
        area = [a for a in p.area if a]
        lowered = [a.lower() for a in area]
        if target in lowered:
            idx = lowered.index(target)
            if idx >= 2:  # area = [country, region, city, ...]
                regions[area[idx - 1]] += 1
    if regions:
        return regions.most_common(1)[0][0]
    return None


def broaden(state: AgentState) -> dict[str, Any]:
    """Widen the search in a fixed, explainable order.

    Reads: search_plan, fetch_attempts, request, postings.
    Writes: search_plan, broaden_log, location_broadened, messages (cleared), errors.
    Order: before round 2 -> add synonym titles and drop title_only;
    before round 3 -> widen location (city -> region / +distance, region -> country)
    and extend max_days_old to 60.
    """
    plan = state["search_plan"]
    request = state["request"]
    done = state.get("fetch_attempts", 1)
    relevant = state.get("relevant_count", 0)
    log: list[str] = []
    errors: list[str] = []
    update: dict[str, Any] = {}
    location_broadened = state.get("location_broadened", False)

    if done == 1:
        result = structured_call(
            TitleSynonyms,
            [
                SystemMessage(prompts.SYNONYM_SYSTEM),
                HumanMessage(f"Role: {request.role}. Existing variants: {plan.title_variants}"),
            ],
            "plan",
        )
        errors += result.errors
        extra = result.value.titles if result.value else []
        # Deterministic additions: the bare role and seniority-free cores of variants.
        cores = [
            " ".join(sorted(key_tokens(v), key=v.lower().find)).title() for v in plan.title_variants
        ]
        variants = list(dict.fromkeys([*plan.title_variants, request.role, *extra, *cores]))
        variants = [v for v in variants if v.strip()][:8]
        update |= {"title_variants": variants, "title_only": False}
        added = [v for v in variants if v not in plan.title_variants]
        what = f"added title variants {', '.join(added)}" if added else "found no new titles"
        log.append(
            f"Round 2 (only {relevant} relevant postings): {what} and dropped title-only matching."
        )
    else:
        scope = request.location_scope
        where = plan.where
        region = _parent_region(state.get("postings", []), where) if where else None
        if scope == "city" and region:
            update["where"] = region
            log_loc = f"widened location from '{where}' to region '{region}'"
            location_broadened = True
        elif scope == "city" or (scope == "unknown" and region is None and where):
            update["distance_km"] = max(plan.distance_km or 0, config.BROADENED_DISTANCE_KM)
            log_loc = f"extended search radius around '{where}' to {update['distance_km']} km"
            location_broadened = True
        elif where:
            update["where"] = ""
            log_loc = f"widened location from '{where}' to the whole country"
            location_broadened = True
        else:
            log_loc = "location already country-wide"
        update["max_days_old"] = max(plan.max_days_old, config.BROADENED_MAX_DAYS_OLD)
        log.append(
            f"Round 3 (only {relevant} relevant postings): {log_loc}; extended posting age to "
            f"{update['max_days_old']} days."
        )

    emit(log[0], retry=done, max_retries=config.MAX_FETCH_ATTEMPTS - 1)
    return {
        "search_plan": plan.model_copy(update=update),
        "broaden_log": log,
        "location_broadened": location_broadened,
        "messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)],
        "errors": errors,
    }
