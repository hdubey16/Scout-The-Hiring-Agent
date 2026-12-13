"""LangGraph stream -> frontend event adapter.

Role: the only place that knows how ``graph.astream(stream_mode=["updates",
"custom", "tasks"])`` chunks map onto the events the React app understands:

  tasks   (start)  -> node_start
  tasks   (end)    -> node_end  (human summary + duration) or error
  updates          -> counters (fetched / unique / relevant / batches) and interrupt
  custom           -> progress  (messages emitted inside nodes via scout.progress.emit)

Keeping this mapping in one module means the run manager and the graph stay
ignorant of the UI, and the mapping is unit-testable without a server.
"""

from __future__ import annotations

import time
from typing import Any

from scout.schemas import MarketBrief

# Readable names for the graph map and mission log.
LABELS = {
    "intake": "Read request",
    "clarify": "Ask you",
    "plan_search": "Plan search",
    "approve_plan": "Approve plan",
    "fetch_agent": "Search agent",
    "tools": "Job search tool",
    "collect_postings": "Collect & dedupe",
    "broaden": "Broaden search",
    "compute_stats": "Compute stats",
    "analyze_batch": "Extract skills",
    "merge_skills": "Merge skills",
    "assess_outlook": "Assess outlook",
    "write_brief": "Write brief",
    "render_markdown": "Save files",
    "save_preferences": "Remember prefs",
}


def _get(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else default


def summarize(node: str, result: dict[str, Any] | None) -> str:
    """One plain-language line describing what a node just did."""
    r = result or {}
    if node == "intake":
        req = r.get("request")
        if r.get("pending_questions"):
            return "Read your request: it needs a quick clarification"
        return f"Read your request: {req.role} in {req.location}" if req else "Read your request"
    if node == "clarify":
        return f"Got your answers (round {r.get('clarify_rounds', '?')})"
    if node == "plan_search":
        plan = r.get("search_plan")
        if plan:
            where = plan.where or "the whole country"
            return (
                f"Planned {len(plan.title_variants)} title variants for {where}, "
                f"last {plan.max_days_old} days"
            )
        return "Planned the search"
    if node == "approve_plan":
        return "Search plan approved"
    if node == "fetch_agent":
        msgs = r.get("messages") or []
        calls = len(getattr(msgs[-1], "tool_calls", []) or []) if msgs else 0
        return f"Chose {calls} search(es) to run" if calls else "Finished this search round"
    if node == "tools":
        return "Ran the job searches"
    if node == "collect_postings":
        return (
            f"{r.get('relevant_count', 0)} relevant of {len(r.get('postings') or [])} unique "
            f"postings (round {r.get('fetch_attempts', '?')})"
        )
    if node == "broaden":
        log = r.get("broaden_log") or []
        return log[0] if log else "Broadened the search"
    if node == "compute_stats":
        return "Computed demand and pay statistics"
    if node == "analyze_batch":
        batches = r.get("batch_results") or []
        if batches:
            b = batches[0]
            return f"Batch {b.batch_index + 1}: skills read from {len(b.items)} postings"
        return "Analysed a batch"
    if node == "merge_skills":
        skills = r.get("skills") or []
        return f"Merged skills; top is {skills[0].skill}" if skills else "Merged skills"
    if node == "assess_outlook":
        sig = r.get("outlook_signals")
        return f"Hiring outlook: {sig.label}" if sig else "Assessed the outlook"
    if node == "write_brief":
        return "Wrote and validated the brief"
    if node == "render_markdown":
        return "Saved brief.json, brief.md and postings.csv"
    if node == "save_preferences":
        return "Remembered your preferences"
    return LABELS.get(node, node)


class EventAdapter:
    """Stateful translator for one run (keeps counters and task start times)."""

    def __init__(self) -> None:
        self.counters = {"fetched": 0, "unique": 0, "relevant": 0, "batches_done": 0,
                         "batches_total": 0}  # fmt: skip
        self._starts: dict[str, float] = {}

    def _counter_event(self) -> dict[str, Any]:
        return {"type": "counters", **self.counters}

    def translate(self, mode: str, chunk: Any) -> list[dict[str, Any]]:
        if mode == "tasks":
            return self._task(chunk)
        if mode == "updates":
            return self._updates(chunk)
        if mode == "custom":
            data = dict(chunk) if isinstance(chunk, dict) else {"message": str(chunk)}
            data.pop("kind", None)
            out = [{"type": "progress", **data}]
            if "batches_total" in data:
                self.counters["batches_total"] = int(data["batches_total"])
                out.append(self._counter_event())
            return out
        return []

    def _task(self, chunk: dict[str, Any]) -> list[dict[str, Any]]:
        name = chunk.get("name", "")
        if name.startswith("__"):
            return []
        task_id = chunk.get("id", name)
        if "input" in chunk:  # task started
            self._starts[task_id] = time.monotonic()
            return [{"type": "node_start", "node": name, "label": LABELS.get(name, name)}]
        started = self._starts.pop(task_id, time.monotonic())
        duration_ms = int((time.monotonic() - started) * 1000)
        if chunk.get("error"):
            return [
                {
                    "type": "error",
                    "node": name,
                    "message": f"{LABELS.get(name, name)} failed: {chunk['error']}",
                    "recoverable": True,
                }
            ]
        paused = bool(chunk.get("interrupts"))
        return [
            {
                "type": "node_end",
                "node": name,
                "label": LABELS.get(name, name),
                "summary": "Waiting for your input"
                if paused
                else summarize(name, chunk.get("result")),
                "duration_ms": duration_ms,
                "paused": paused,
            }
        ]

    def _updates(self, chunk: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for node, update in chunk.items():
            if node == "__interrupt__":
                for intr in update:
                    out.append({"type": "interrupt", "pause": intr.value or {}})
                continue
            before = dict(self.counters)
            if node == "collect_postings":
                self.counters["fetched"] = _get(update, "total_fetched", self.counters["fetched"])
                self.counters["unique"] = len(_get(update, "postings") or [])
                self.counters["relevant"] = _get(update, "relevant_count", 0)
            elif node == "merge_skills" and _get(update, "relevant_count") is not None:
                self.counters["relevant"] = update["relevant_count"]
            elif node == "analyze_batch":
                self.counters["batches_done"] += 1
            if self.counters != before:
                out.append(self._counter_event())
        return out


def brief_ready_event(brief: MarketBrief) -> dict[str, Any]:
    return {
        "type": "brief_ready",
        "outlook": brief.hiring_outlook.label,
        "summary": brief.summary,
    }
