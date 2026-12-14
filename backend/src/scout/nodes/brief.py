"""Brief writing, validation, rendering and preference saving.

``write_brief`` is where language meets numbers. The LLM receives only the
computed facts (never raw postings) and writes prose. Python then:
  * checks every number in the prose against the facts (validate.py),
    retrying once with feedback and dropping anything still unsupported;
  * sets the outlook label from the deterministic rule;
  * recomputes each insight's confidence from its postings count;
  * builds the salary band, evidence ids and run notes itself.
If the LLM fails entirely, or there is no data, a deterministic brief is
produced instead, so the run always ends with an honest document.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime

from scout import config, llm, memory, prompts
from scout.analysis.outlook import confidence_for
from scout.llm import structured_call
from scout.render import render, write_outputs
from scout.routing import country_supported
from scout.schemas import (
    BriefDraft,
    HiringOutlook,
    Insight,
    InsightDraft,
    MarketBrief,
    MarketStats,
    Posting,
    Recommendations,
    RunNotes,
    SalaryBand,
    SkillCount,
)
from scout.state import AgentState
from scout.validate import allowed_values, find_numbers, unsupported_numbers

OUTLOOK_WORDS = ("Favourable", "Competitive", "Hard to fill")


# --------------------------------------------------------------------------- facts
def build_facts(state: AgentState) -> dict[str, Any]:
    """The only data the writer LLM sees: computed stats, skills, outlook, notes."""
    s: MarketStats = state["stats"]
    sal = s.salary
    signals = state["outlook_signals"]
    return {
        "request": state["request"].model_dump(),
        "demand": {
            "relevant_count": s.relevant_count,
            "total_unique_fetched": s.total_unique,
            "adzuna_market_wide_count": s.adzuna_total_count,
            "share_posted_last_7_days": s.recency.share_7d,
            "share_posted_last_14_days": s.recency.share_14d,
            "share_posted_last_30_days": s.recency.share_30d,
            "newest_posting": s.recency.newest.date().isoformat() if s.recency.newest else None,
            "oldest_posting": s.recency.oldest.date().isoformat() if s.recency.oldest else None,
            "distinct_employers": s.distinct_employers,
            "top_employer_share": s.top_employer_share,
            "top_employers": [e.model_dump() for e in s.top_employers[:5]],
            "work_mode_mentions": s.work_mode_split,
        },
        "salary": sal.model_dump(exclude={"notes", "values"}) | {"notes": sal.notes}
        if sal
        else None,
        "top_skills": [
            {"skill": k.skill, "posting_count": k.posting_count, "share": k.share}
            for k in state.get("skills", [])[:10]
        ],
        "outlook": {
            "label": signals.label,
            "rule_reason": signals.reason,
            "signals": signals.rules_fired,
        },
        "broadening_steps": state.get("broaden_log", []),
        "location_broadened": state.get("location_broadened", False),
        "assumptions": state.get("assumptions", []),
    }


def _confidence_rules() -> str:
    return (
        f"High: postings_behind >= {config.CONF_HIGH_MIN_POSTINGS} (pay insights also need "
        f">= {config.CONF_HIGH_MIN_DISCLOSED} disclosed salaries and (p75-p25)/median <= "
        f"{config.CONF_HIGH_MAX_PAY_SPREAD}). Medium: {config.CONF_MEDIUM_MIN_POSTINGS}-"
        f"{config.CONF_HIGH_MIN_POSTINGS - 1} postings, or many postings with dispersed "
        f"evidence. Low: < {config.CONF_MEDIUM_MIN_POSTINGS} postings, insufficient salary data, "
        "or any search broadened beyond the requested location."
    )


# --------------------------------------------------------------------------- deterministic parts
def deterministic_insights(stats: MarketStats, skills: list[SkillCount]) -> list[InsightDraft]:
    """Plain insights built straight from stats (used when the LLM cannot write)."""
    n = stats.relevant_count
    out = [
        InsightDraft(
            text=f"{n} relevant postings were found; {stats.recency.share_14d:.0%} were posted "
            "in the last 14 days.",
            category="demand", confidence="Low", postings_behind=n, confidence_reason="",
        )
    ]  # fmt: skip
    if stats.top_employers:
        top = stats.top_employers[0]
        out.append(
            InsightDraft(
                text=f"{stats.distinct_employers} employers are hiring; the largest, {top.name}, "
                f"accounts for {stats.top_employer_share:.0%} of postings.",
                category="competition",
                confidence="Low",
                postings_behind=n,
                confidence_reason="",
            )  # fmt: skip
        )
    for k in skills[:2]:
        out.append(
            InsightDraft(
                text=f"{k.skill} is requested in {k.posting_count} postings ({k.share:.0%}).",
                category="skills",
                confidence="Low",
                postings_behind=k.posting_count,
                confidence_reason="",
            )  # fmt: skip
        )
    sal = stats.salary
    if sal and sal.sufficient:
        out.append(
            InsightDraft(
                text=f"Employer-disclosed pay has a median of {sal.currency} {sal.median:,.0f} "
                f"(middle half {sal.p25:,.0f} to {sal.p75:,.0f}), from {sal.n_disclosed} postings.",
                category="compensation",
                confidence="Low",
                postings_behind=sal.n_disclosed,
                confidence_reason="",
            )  # fmt: skip
        )
    return out


def deterministic_summary(state: AgentState) -> str:
    req = state["request"]
    s: MarketStats = state["stats"]
    label = state["outlook_signals"].label
    return (
        f"We found {s.relevant_count} relevant {req.role} postings for {req.location} from "
        f"{s.distinct_employers} employers. The hiring outlook is {label}."
    )


def salary_band(stats: MarketStats) -> SalaryBand | None:
    sal = stats.salary
    if sal is None:
        return None
    if not sal.sufficient:
        return SalaryBand(
            currency=sal.currency,
            basis=f"insufficient disclosed salary data ({sal.n_disclosed} employer-posted "
            f"salaries; need {config.MIN_DISCLOSED_FOR_STATS})",
        )
    return SalaryBand(
        low=sal.p25,
        high=sal.p75,
        currency=sal.currency,
        basis=f"p25 to p75 of {sal.n_disclosed} employer-disclosed postings",
    )


def evidence_ids(
    insight: InsightDraft, relevant: list[Posting], skills_by_posting: dict[str, set[str]]
) -> list[str]:
    """Pick up to 5 postings that back an insight (chosen by Python, not the LLM)."""
    text = insight.text.lower()
    if insight.category == "skills":
        named = {s for ss in skills_by_posting.values() for s in ss if s.lower() in text}
        ids = [p.id for p in relevant if skills_by_posting.get(p.id, set()) & named]
    elif insight.category == "compensation":
        ids = [
            p.id for p in relevant if not p.salary_is_predicted and (p.salary_min or p.salary_max)
        ]
    elif insight.category == "competition":
        ids = [p.id for p in relevant if p.company.lower() in text] or [p.id for p in relevant]
    else:
        ids = [
            p.id
            for p in sorted(
                relevant, key=lambda p: p.created or datetime.min.replace(tzinfo=UTC), reverse=True
            )
        ]
    return ids[:5]


def expected_postings_behind(
    insight: InsightDraft, stats: MarketStats, skills: list[SkillCount]
) -> int:
    if insight.category == "compensation" and stats.salary:
        return stats.salary.n_disclosed
    if insight.category == "skills":
        for k in skills:
            if k.skill.lower() in insight.text.lower():
                return k.posting_count
    return stats.relevant_count


def run_notes(state: AgentState, extra_assumptions: list[str], extra_errors: list[str]) -> RunNotes:
    s: MarketStats | None = state.get("stats")
    batches = state.get("batch_results", [])
    return RunNotes(
        questions_and_answers=state.get("clarifications", []),
        postings_fetched=state.get("total_fetched", 0),
        postings_unique=len(state.get("postings", [])),
        postings_relevant=s.relevant_count if s else 0,
        postings_analysed=sum(len(b.items) for b in batches),
        batches_run=len(batches),
        fetch_attempts=state.get("fetch_attempts", 0),
        broadening_steps=state.get("broaden_log", []),
        assumptions=list(dict.fromkeys([*state.get("assumptions", []), *extra_assumptions])),
        errors=[*state.get("errors", []), *extra_errors],
        model_used=llm.model_label(),
        generated_at=datetime.now(UTC),
    )


# --------------------------------------------------------------------------- write_brief
def _draft_issues(draft: BriefDraft, allowed: set[float]) -> list[str]:
    texts = [draft.summary, draft.outlook_reason, *draft.recommendations.jd_tips]
    texts += [i.text for i in draft.insights]
    return [n for t in texts for n in unsupported_numbers(t, allowed)]


def _no_data_brief(state: AgentState) -> tuple[str, list[str]]:
    req = state["request"]
    if not req.country_code and any(e.startswith("IntakeResult") for e in state.get("errors", [])):
        # The model could not read the request (outage / quota): say that, truthfully.
        summary = (
            "The language model was unavailable, so the request could not be read and no "
            "postings were searched (see Errors in the run notes). No market statistics are "
            "reported."
        )
        steps = [
            "Check the LLM API key and quota, then retry.",
            "Configure a fallback model (LLM_FALLBACK_PROVIDER / LLM_FALLBACK_MODEL).",
        ]
    elif not country_supported(state):
        summary = (
            f"No job data is available for {req.location}: the Adzuna API does not cover "
            f"country '{req.country_code or 'unknown'}', so no market statistics could be computed."
        )
        steps = [
            "Choose a location in a country Adzuna covers (e.g. India, US, UK, Germany).",
            "Use another licensed data source for this country.",
        ]
    elif state.get("total_fetched", 0) == 0 and any(
        e.startswith("search_jobs") for e in state.get("errors", [])
    ):
        # The API failed: say so, never "no jobs found" (that would be a false claim).
        summary = (
            f"The job search for {req.role} in {req.location} could not be completed: every call "
            "to the Adzuna API failed (see Errors in the run notes), so no postings were retrieved "
            "and no market statistics are reported."
        )
        steps = [
            "Check the Adzuna keys and quota, then retry.",
            "Retry later if the API was rate-limited or unavailable.",
        ]
    else:
        summary = (
            f"No relevant {req.role} postings were found for {req.location} on Adzuna, even after "
            f"{state.get('fetch_attempts', 0)} search rounds, so no market statistics are reported."
        )
        steps = [
            "Try alternative job titles or a wider location.",
            "Check whether this role is usually advertised on job boards in this market.",
            "Re-run later: postings change daily.",
        ]
    return summary, steps


def write_brief(state: AgentState) -> dict[str, Any]:
    """Write and validate the brief.

    Reads: request, stats, skills, outlook_signals, broaden_log, assumptions,
    location_broadened, postings, batch_results, clarifications, errors.
    Writes: brief, errors, assumptions.
    """
    req = state["request"]
    stats: MarketStats = state["stats"]
    skills: list[SkillCount] = state.get("skills", [])
    signals = state["outlook_signals"]
    broadened = state.get("location_broadened", False)
    errors: list[str] = []
    assumptions: list[str] = []
    relevant = [p for p in state.get("postings", []) if p.relevant]
    outlook = HiringOutlook(label=signals.label, reason=signals.reason)

    if stats.relevant_count == 0:
        summary, steps = _no_data_brief(state)
        brief = MarketBrief(
            request=req,
            summary=summary,
            insights=[],
            recommendations=Recommendations(
                job_title=req.role, salary_band=salary_band(stats), next_steps=steps
            ),
            hiring_outlook=outlook,
            stats=stats,
            top_skills=[],
            run_notes=run_notes(state, assumptions, errors),
        )
        return {"brief": brief}

    facts = build_facts(state)
    allowed = allowed_values(stats, skills, signals)
    for text in [*facts["broadening_steps"], *facts["assumptions"]]:
        allowed |= {v for _, v, _ in find_numbers(text)}

    msgs = [
        SystemMessage(
            prompts.BRIEF_SYSTEM.format(
                confidence_rules=_confidence_rules(), outlook_label=signals.label
            )
        ),
        HumanMessage(prompts.BRIEF_USER.format(data=json.dumps(facts, default=str, indent=1))),
    ]
    result = structured_call(BriefDraft, msgs, "write")
    errors += result.errors
    draft = result.value
    if draft is not None and (bad := _draft_issues(draft, allowed)):
        errors.append(f"write_brief: unsupported numbers {bad[:10]}; retrying once with feedback.")
        retry = structured_call(
            BriefDraft,
            [*msgs, HumanMessage(prompts.BRIEF_RETRY.format(bad=", ".join(bad[:20])))],
            "write",
            retries=1,
        )
        errors += retry.errors
        if retry.value is not None:
            draft = retry.value

    if draft is None:
        errors.append("write_brief: LLM brief failed; produced a deterministic brief instead.")
        draft = BriefDraft(
            summary=deterministic_summary(state),
            insights=deterministic_insights(stats, skills),
            recommendations={"job_title": req.role, "lead_skills": [k.skill for k in skills[:5]]},
            outlook_reason=signals.reason,
        )

    # (a) number traceability: drop or replace anything still unsupported.
    summary = draft.summary
    if bad := unsupported_numbers(summary, allowed):
        errors.append(f"validator: summary had unsupported numbers {bad}; used a plain summary.")
        summary = deterministic_summary(state)
    kept: list[InsightDraft] = []
    for ins in draft.insights:
        if bad := unsupported_numbers(ins.text, allowed):
            errors.append(
                f"validator: dropped insight with unsupported numbers {bad}: {ins.text[:80]}"
            )
        else:
            kept.append(ins)
    tips = [t for t in draft.recommendations.jd_tips if not unsupported_numbers(t, allowed)]

    # (b) outlook label is fixed by the rule; reject a reason that contradicts it.
    reason = draft.outlook_reason
    other_labels = [w for w in OUTLOOK_WORDS if w != signals.label and w.lower() in reason.lower()]
    if unsupported_numbers(reason, allowed) or other_labels:
        errors.append("validator: outlook reason replaced with the rule's reason.")
        reason = signals.reason
    outlook = HiringOutlook(label=signals.label, reason=reason)

    # (c) postings_behind must be a real count; confidence comes from the rule.
    skills_by_posting: dict[str, set[str]] = {}
    for br in state.get("batch_results", []):
        for it in br.items:
            skills_by_posting[it.posting_id] = {s for s in it.skills}
    for k in skills:  # include canonical names so "PostgreSQL" matches "postgres" postings
        for raw in skills_by_posting.values():
            if raw & ({k.skill, *k.variants_merged}):
                raw.add(k.skill)
    insights: list[Insight] = []
    for ins in kept:
        behind = ins.postings_behind
        if behind > stats.relevant_count:
            fixed = expected_postings_behind(ins, stats, skills)
            errors.append(f"validator: postings_behind {behind} -> {fixed} for '{ins.text[:50]}'")
            behind = fixed
        level, why = confidence_for(ins.category, behind, stats, broadened)
        insights.append(
            Insight(
                text=ins.text,
                category=ins.category,
                confidence=level,
                postings_behind=behind,
                # Always the deterministic reason: it names the threshold applied, so the
                # model cannot misstate it (a real run cited the wrong salary minimum).
                confidence_reason=why,
                evidence_posting_ids=evidence_ids(ins, relevant, skills_by_posting),
            )
        )

    names = {k.skill.lower(): k.skill for k in skills}
    lead = [names[s.lower()] for s in draft.recommendations.lead_skills if s.lower() in names]
    lead = list(dict.fromkeys(lead + [k.skill for k in skills if len(lead) < 3]))[:6]
    if not lead and not skills:
        assumptions.append("No skills could be extracted, so no lead skills are recommended.")

    brief = MarketBrief(
        request=req,
        summary=summary,
        insights=insights[:8],
        recommendations=Recommendations(
            job_title=draft.recommendations.job_title or req.role,
            salary_band=salary_band(stats),
            lead_skills=lead,
            jd_tips=tips[:3],
        ),
        hiring_outlook=outlook,
        stats=stats,
        top_skills=skills,
        run_notes=run_notes(state, assumptions, errors),
    )
    return {"brief": brief, "errors": errors, "assumptions": assumptions}


# --------------------------------------------------------------------------- render / save
def render_markdown(state: AgentState) -> dict[str, Any]:
    """Render Markdown and write brief.json, brief.md, postings.csv and skills.csv.

    Reads: brief, postings, posting_skills, thread_id. Writes: brief_markdown, output_dir.
    The two CSVs let anyone recompute every number in the brief from the postings.
    """
    brief: MarketBrief = state["brief"]
    md = render(brief)
    thread = state.get("thread_id") or datetime.now(UTC).strftime("run-%Y%m%d-%H%M%S")
    out_dir = write_outputs(
        brief, md, state.get("postings", []), thread, state.get("posting_skills", {})
    )
    return {"brief_markdown": md, "output_dir": str(out_dir)}


def save_preferences(state: AgentState, runtime: Runtime) -> dict[str, Any]:
    """Persist explicit preferences (currency, last location) to the long-term Store.

    Reads: request, user_id. Writes: nothing to state; writes the Store namespace
    ("preferences", user_id).
    """
    req = state["request"]
    prefs = {"last_location": req.location}
    if req.currency:
        prefs["currency"] = req.currency.upper()
    memory.save_prefs(runtime.store if runtime else None, state.get("user_id"), prefs)
    return {}
