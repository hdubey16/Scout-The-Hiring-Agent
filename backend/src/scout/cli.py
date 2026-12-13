"""Command-line interface: run the graph, answer interrupts on stdin, print the brief.

Usage::

    python -m scout.cli "Data Analyst, Bangalore"
    python -m scout.cli "Engineer, Texas" --non-interactive "Software engineer|Whole state"
    python -m scout.cli --thread-id <id>          # resume a paused run after a restart

Interrupt/resume: when the graph hits ``interrupt()``, streaming stops and the
checkpointer has saved the run. We read the pending interrupt from
``graph.get_state(config).interrupts``, collect answers, and continue with
``Command(resume=answers)`` on the *same* thread_id.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections.abc import Callable
from typing import Any

from langgraph.types import Command

from scout import config, llm
from scout.graph import build_graph, default_persistence
from scout.tools.adzuna import AdzunaAuthError, credentials


class ThreadInUseError(ValueError):
    """A new request was given for a thread_id that already holds a run."""


class AnswerFeed:
    """Supplies answers to interrupts: scripted (non-interactive) or from stdin."""

    def __init__(self, scripted: list[str] | None, input_fn: Callable[[str], str] = input):
        self.scripted = list(scripted) if scripted is not None else None
        self.input_fn = input_fn

    def next(self, prompt: str) -> str:
        if self.scripted is None:
            return self.input_fn(prompt)
        answer = self.scripted.pop(0) if self.scripted else ""
        print(f"{prompt}{answer}")
        return answer


def answer_interrupt(value: dict[str, Any], feed: AnswerFeed, transcript: list[dict]) -> Any:
    """Turn one interrupt payload into a resume value."""
    if value.get("type") == "clarify":
        print(f"\nI need a little more detail (round {value.get('round')}):")
        answers = [feed.next(f"  ? {q}\n    > ") for q in value["questions"]]
        transcript.append(
            {"round": value.get("round"), "questions": value["questions"], "answers": answers}
        )
        return answers
    if value.get("type") == "approve_plan":
        print("\nProposed search plan:\n" + json.dumps(value["plan"], indent=2, default=str))
        reply = feed.next('  Approve? [Y]es / or JSON edits, e.g. {"max_days_old": 60}\n    > ')
        transcript.append({"plan_approval": reply or "yes"})
        reply = reply.strip()
        if reply.startswith("{"):
            try:
                return {"edits": json.loads(reply)}
            except json.JSONDecodeError:
                print("  (could not parse edits; approving the plan as is)")
        return {"approve": True}
    return None


def run(
    request: str | None,
    *,
    thread_id: str | None = None,
    user_id: str = "default",
    plan_approval: bool | None = None,
    answers: list[str] | None = None,
    graph=None,
    input_fn: Callable[[str], str] = input,
) -> tuple[dict[str, Any], list[dict]]:
    """Run (or resume) one thread to completion. Returns (final state, Q&A transcript)."""
    if graph is None:
        checkpointer, store = default_persistence()
        graph = build_graph(checkpointer=checkpointer, store=store)
    thread_id = thread_id or uuid.uuid4().hex[:12]
    cfg = {"configurable": {"thread_id": thread_id}}
    feed = AnswerFeed(answers, input_fn)
    transcript: list[dict] = []
    print(f"thread_id: {thread_id}")

    snapshot = graph.get_state(cfg)
    if request and snapshot.values:
        # A new request on a used thread would silently inherit its old answers.
        raise ThreadInUseError(
            f"thread '{thread_id}' already has a run; omit the request to resume it, "
            "or use a new --thread-id."
        )
    if request:
        next_input: Any = {
            "raw_request": request,
            "user_id": user_id,
            "thread_id": thread_id,
            "plan_approval": config.PLAN_APPROVAL if plan_approval is None else plan_approval,
        }
    elif snapshot.interrupts:
        next_input = Command(
            resume=answer_interrupt(snapshot.interrupts[0].value, feed, transcript)
        )
    elif snapshot.next:
        next_input = None  # resume a run that stopped for another reason
    else:
        return dict(snapshot.values), transcript

    while True:
        for update in graph.stream(next_input, cfg, stream_mode="updates"):
            for node in update:
                if node != "__interrupt__":
                    print(f"  - {node}")
        snapshot = graph.get_state(cfg)
        if not snapshot.interrupts:
            break
        next_input = Command(
            resume=answer_interrupt(snapshot.interrupts[0].value, feed, transcript)
        )
    return dict(snapshot.values), transcript


def preflight() -> str | None:
    """Return a readable error if keys/config are missing, else None."""
    try:
        llm.check_llm_config()
        credentials()
    except (llm.LLMConfigError, AdzunaAuthError) as exc:
        return str(exc)
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Talent Market Scout: hiring request -> market brief")
    p.add_argument("request", nargs="?", help='e.g. "Data Analyst, Bangalore"')
    p.add_argument("--thread-id", help="resume (or name) a thread")
    p.add_argument("--user-id", default="default", help="key for saved preferences")
    p.add_argument("--approve-plan", action="store_true", help="pause to approve the plan")
    p.add_argument("--seniority", help="intern|junior|mid|senior|lead")
    p.add_argument("--work-mode", help="remote|hybrid|on-site")
    p.add_argument("--currency", help="preferred currency code, e.g. USD")
    p.add_argument("--non-interactive", metavar="A1|A2", help="answers to use instead of stdin")
    args = p.parse_args(argv)

    if not args.request and not args.thread_id:
        p.error("give a request, or --thread-id to resume")
    if err := preflight():
        print(f"Configuration error: {err}", file=sys.stderr)
        return 2

    request = args.request
    extras = [
        f"{k}: {v}"
        for k, v in (
            ("seniority", args.seniority),
            ("work mode", args.work_mode),
            ("currency", args.currency),
        )
        if v
    ]
    if request and extras:
        request = f"{request} ({'; '.join(extras)})"
    answers = args.non_interactive.split("|") if args.non_interactive is not None else None

    try:
        state, _ = run(
            request,
            thread_id=args.thread_id,
            user_id=args.user_id,
            plan_approval=args.approve_plan or None,
            answers=answers,
        )
    except ThreadInUseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print("\n" + (state.get("brief_markdown") or "(no brief produced)"))
    if state.get("output_dir"):
        print(f"\nSaved to: {state['output_dir']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
