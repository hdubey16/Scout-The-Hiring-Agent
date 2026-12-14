"""Conditional-edge functions: pure Python, no LLM, no side effects.

Role in the graph: these decide where the run goes next. LangGraph calls them
with the current state and follows the returned node name (or ``Send`` list).
Keeping them pure makes every routing decision unit-testable and explainable.

Deviation from the brief: the spec asks the routers to *record* assumptions,
but a conditional-edge function cannot write state. The node that runs just
before each router (``intake`` / ``collect_postings``) writes the assumption,
and the router only reads state.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.messages import ToolMessage

from scout import config
from scout.state import AgentState


def route_after_intake(state: AgentState) -> Literal["clarify", "plan_search"]:
    """Pause to ask questions only if intake has some and the round cap isn't hit."""
    if state.get("pending_questions") and state.get("clarify_rounds", 0) < (
        config.MAX_CLARIFY_ROUNDS
    ):
        return "clarify"
    return "plan_search"


def route_after_plan(state: AgentState) -> Literal["approve_plan", "fetch_agent"]:
    """Pause for plan approval only when this run asked for it."""
    return "approve_plan" if state.get("plan_approval") else "fetch_agent"


def country_supported(state: AgentState) -> bool:
    req = state.get("request")
    code = (req.country_code or "").lower() if req else ""
    return code in config.SUPPORTED_COUNTRIES


def last_round_all_failed(state: AgentState) -> bool:
    """True if this round made tool calls and every one of them returned an error."""
    results = [
        m.artifact
        for m in state.get("messages", []) or []
        if isinstance(m, ToolMessage) and isinstance(m.artifact, dict)
    ]
    return bool(results) and all(r.get("error") for r in results)


def can_broaden(state: AgentState) -> bool:
    """A further fetch round is allowed and could help."""
    return (
        state.get("fetch_attempts", 0) < config.MAX_FETCH_ATTEMPTS
        and country_supported(state)
        and not last_round_all_failed(state)
    )


def route_after_analysis(state: AgentState) -> Literal["broaden", "assess_outlook"]:
    """Second look at "enough postings?", after the LLM relevance check.

    The title filter can pass postings the LLM then judges a different role, so
    the count that matters is the one after analysis. If it fell below the
    minimum and a retry is left, broaden and fetch again (the at-most-twice cap
    is shared with route_after_fetch via fetch_attempts).
    """
    if state.get("relevant_count", 0) < config.MIN_RELEVANT and can_broaden(state):
        return "broaden"
    return "assess_outlook"


def route_after_fetch(state: AgentState) -> Literal["broaden", "compute_stats"]:
    """Fetch again (broadened) while evidence is thin and retries remain.

    Skips broadening when it cannot help: unsupported country, or every API
    call in the round failed (more calls would just hit the same outage).
    """
    if not country_supported(state) or last_round_all_failed(state):
        return "compute_stats"
    if (
        state.get("relevant_count", 0) < config.MIN_RELEVANT
        and state.get("fetch_attempts", 0) < config.MAX_FETCH_ATTEMPTS
    ):
        return "broaden"
    return "compute_stats"
