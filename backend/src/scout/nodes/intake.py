"""Intake and clarification nodes (the human-in-the-loop entry point).

Two nodes on purpose: ``intake`` does the LLM work and decides *what* to ask;
``clarify`` only pauses. LangGraph re-executes a node from its first line when
a run resumes after ``interrupt()``, so an LLM call placed before the
interrupt in the same node would run twice (cost, and possibly different
questions). Splitting them keeps the paused node side-effect free.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from scout import config, memory, prompts
from scout.llm import structured_call
from scout.schemas import QA, IntakeResult, ParsedRequest
from scout.state import AgentState

VAGUE_ANSWERS = {"", "idk", "dont know", "don't know", "not sure", "no idea", "whatever", "?"}


def _format_qa(qas: list[QA]) -> str:
    if not qas:
        return "(none yet)"
    return "\n".join(f"- [round {q.round}] {q.question} -> {q.answer}" for q in qas)


def _fallback_request(raw: str) -> ParsedRequest:
    """Degraded parse when every LLM attempt failed: 'Role, Location' split on a comma."""
    role, _, location = raw.partition(",")
    return ParsedRequest(
        role=role.strip() or raw.strip(),
        location=location.strip() or "unknown",
        country_code=None,
        location_scope="unknown",
    )


def intake(state: AgentState, runtime: Runtime) -> dict[str, Any]:
    """Parse the request and decide whether to ask the user anything.

    Reads: raw_request, clarifications, clarify_rounds, assumptions, user_id (+ Store prefs).
    Writes: request, pending_questions, assumptions, errors.
    Why: a single place that understands the request. On re-entry after
    ``clarify`` it re-reads the original text plus every answer, so the
    request always reflects the latest information.
    """
    raw = state["raw_request"]
    qas = state.get("clarifications", [])
    rounds = state.get("clarify_rounds", 0)
    prefs = memory.load_prefs(runtime.store if runtime else None, state.get("user_id"))
    existing = set(state.get("assumptions", []))
    new_assumptions: list[str] = []
    errors: list[str] = []

    msgs = [
        SystemMessage(
            prompts.INTAKE_SYSTEM.format(supported=", ".join(sorted(config.SUPPORTED_COUNTRIES)))
        ),
        HumanMessage(
            prompts.INTAKE_USER.format(raw_request=raw, qa=_format_qa(qas), prefs=prefs or "(none)")
        ),
    ]
    result = structured_call(IntakeResult, msgs, "plan")
    errors += result.errors
    if result.value is None:
        parsed = IntakeResult(request=_fallback_request(raw), is_clear=True)
        new_assumptions.append(
            "Request parsing by the LLM failed; used the text before/after the first comma "
            "as role/location."
        )
    else:
        parsed = result.value

    request = parsed.request
    if request.country_code:
        request = request.model_copy(update={"country_code": request.country_code.lower()})
    new_assumptions += parsed.assumptions

    # Long-term memory: a saved currency applies only if the user did not state one.
    if prefs.get("currency") and not request.currency:
        request = request.model_copy(update={"currency": prefs["currency"]})
        new_assumptions.append(f"Applied your saved currency preference ({prefs['currency']}).")

    questions = [] if parsed.is_clear else list(parsed.questions)[: config.MAX_QUESTIONS]
    ambiguities = [] if parsed.is_clear else list(parsed.ambiguities)

    supported = (request.country_code or "") in config.SUPPORTED_COUNTRIES
    # Only ask about the country when the model actually read the request and found it
    # unsupported. If the model failed, "unknown country" is our gap, not the user's:
    # asking them would be a misleading question (the brief reports the LLM failure).
    model_read_request = result.value is not None
    if model_read_request and not supported and not any("country" in q.lower() for q in questions):
        ambiguities.append(
            f"Country '{request.country_code or 'unknown'}' is not covered by the Adzuna API."
        )
        questions = [
            *questions[: config.MAX_QUESTIONS - 1],
            "Adzuna has no job data for that country. Which supported country should I use "
            "(e.g. India, US, UK, Germany, Australia, Singapore)?",
        ]
    if not questions and not parsed.is_clear:
        # Model said unclear but asked nothing: proceed on its best reading, say so.
        new_assumptions += [f"Ambiguity noted but no question asked: {a}" for a in ambiguities]

    if questions and rounds >= config.MAX_CLARIFY_ROUNDS:
        # Cap reached: proceed with the most common interpretation, documented.
        for amb in ambiguities or ["request still ambiguous"]:
            new_assumptions.append(
                f"Still unclear after {rounds} clarification rounds ({amb}); proceeding with "
                f"role '{request.role}' in '{request.location}'."
            )
        if not supported:
            new_assumptions.append(
                f"No supported country could be resolved ('{request.country_code}'); the brief "
                "will report that no data is available."
            )
        questions = []

    return {
        "request": request,
        "pending_questions": questions,
        "assumptions": [a for a in dict.fromkeys(new_assumptions) if a not in existing],
        "errors": errors,
    }


def _normalise_answers(resume: Any, questions: list[str]) -> list[str]:
    """Accept a list, a {question: answer} dict, a {'answers': [...]} dict or a string."""
    if isinstance(resume, dict) and "answers" in resume:
        resume = resume["answers"]
    if isinstance(resume, dict):
        return [str(resume.get(q, "")) for q in questions]
    if isinstance(resume, str):
        resume = resume.split("|") if len(questions) > 1 else [resume]
    answers = [str(a).strip() for a in (resume or [])]
    return (answers + [""] * len(questions))[: len(questions)]


def clarify(state: AgentState) -> dict[str, Any]:
    """Pause the run and wait for answers (human-in-the-loop).

    Reads: pending_questions, clarify_rounds. Writes: clarifications (append),
    clarify_rounds, pending_questions (cleared).
    Why: ``interrupt()`` saves a checkpoint and returns control to the caller;
    ``Command(resume=answers)`` on the same thread_id re-runs this node and
    ``interrupt()`` then returns the answers. Nothing before it has side effects.
    """
    questions = state.get("pending_questions", [])
    round_no = state.get("clarify_rounds", 0) + 1
    resume = interrupt({"type": "clarify", "questions": questions, "round": round_no})
    answers = _normalise_answers(resume, questions)
    qa = [
        QA(
            question=q,
            answer=a if a.lower() not in VAGUE_ANSWERS else f"(vague: '{a}')",
            round=round_no,
        )
        for q, a in zip(questions, answers, strict=True)
    ]
    return {"clarifications": qa, "clarify_rounds": round_no, "pending_questions": []}
