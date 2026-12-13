"""Search planning and the optional plan-approval pause.

``plan_search`` turns the parsed request into a ``SearchPlan`` (LLM, because
knowing that "Bangalore" is also spelled "Bengaluru" is language knowledge).
Python then pins the fields the model must not change (country) and clamps
sizes. ``approve_plan`` is a second, optional human-in-the-loop pause.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from pydantic import ValidationError

from scout import prompts
from scout.llm import structured_call
from scout.schemas import ParsedRequest, SearchPlan
from scout.state import AgentState


def default_plan(request: ParsedRequest) -> SearchPlan:
    """Deterministic plan used when the LLM fails: role as-is plus a senior variant."""
    variants = [request.role]
    if request.seniority not in ("any", "mid"):
        variants.insert(0, f"{request.seniority.title()} {request.role}")
    return SearchPlan(
        title_variants=variants,
        where=request.location,
        country=(request.country_code or "").lower(),
        rationale="Fallback plan built without the LLM: role and location as given.",
    )


def plan_search(state: AgentState) -> dict[str, Any]:
    """Build the search plan.

    Reads: request. Writes: search_plan, plan_approved, assumptions, errors.
    Why: separating *what to search* from *running searches* lets the user
    approve or edit the plan, and lets ``broaden`` modify it in fixed steps.
    """
    request = state["request"]
    country = (request.country_code or "").lower()
    result = structured_call(
        SearchPlan,
        [
            SystemMessage(prompts.PLAN_SYSTEM),
            HumanMessage(
                prompts.PLAN_USER.format(request=request.model_dump_json(), country=country)
            ),
        ],
        "plan",
    )
    assumptions: list[str] = []
    if result.value is None:
        plan = default_plan(request)
        assumptions.append("Search planning by the LLM failed; used a basic fallback plan.")
    else:
        plan = result.value
    # Python owns these: the model may not move the search to another country,
    # and an over-long variant list would blow the tool-call budget.
    plan = plan.model_copy(
        update={
            "country": country,
            "title_variants": list(dict.fromkeys(plan.title_variants))[:5],
            "where": plan.where or request.location,
        }
    )
    return {
        "search_plan": plan,
        "plan_approved": False,
        "assumptions": assumptions,
        "errors": result.errors,
    }


def approve_plan(state: AgentState) -> dict[str, Any]:
    """Optional pause: show the plan; resume with approval or edits.

    Resume value: ``True`` / ``"yes"`` / ``{"approve": True}`` to accept, or
    ``{"edits": {"title_variants": [...], "max_days_old": 60}}`` to change it.
    Edits are validated into ``SearchPlan``; invalid edits are rejected and logged.
    """
    plan = state["search_plan"]
    resume = interrupt({"type": "approve_plan", "plan": plan.model_dump()})
    edits = resume.get("edits") if isinstance(resume, dict) else None
    if not edits:
        return {"plan_approved": True}
    try:
        new_plan = SearchPlan.model_validate({**plan.model_dump(), **edits})
    except ValidationError as exc:
        return {
            "plan_approved": True,
            "errors": [f"Plan edits rejected (invalid): {exc.errors()[:2]}"],
        }
    new_plan = new_plan.model_copy(update={"country": plan.country})
    return {
        "search_plan": new_plan,
        "plan_approved": True,
        "assumptions": [f"User edited the search plan: {sorted(edits)}."],
    }
