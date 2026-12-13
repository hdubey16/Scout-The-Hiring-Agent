"""Run manager: background graph runs, per-run event buffers, resume and snapshots.

Role: the web counterpart of ``scout.cli.run``. A run is driven by
``graph.astream`` in a background asyncio task; every translated event gets
an incrementing id and is kept in an in-memory buffer so a reconnecting
browser (``Last-Event-ID``) replays what it missed. The SQLite checkpointer
stays the source of truth: after a server restart the buffer is gone, but
``snapshot()`` rebuilds status, pending interrupt, counters and the brief
from the checkpoint, and ``resume()`` still works on the same thread_id.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from api.events import EventAdapter, brief_ready_event
from scout import memory
from scout.graph import SERDE, build_graph
from scout.schemas import SearchPlan

STREAM_MODES = ["updates", "custom", "tasks"]


class RunNotFound(KeyError):
    pass


class RunConflict(RuntimeError):
    """The run is not in a state that allows this action (HTTP 409)."""


@dataclass
class RunRecord:
    thread_id: str
    status: str = "running"  # running | paused | done | error
    events: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    adapter: EventAdapter = field(default_factory=EventAdapter)
    task: asyncio.Task | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)


def visited_nodes(values: dict[str, Any]) -> list[str]:
    """Which nodes a checkpointed run has been through, derived from its state.

    Used after a restart, when the live event buffer is gone.
    """
    checks = [
        ("intake", "request"), ("clarify", "clarifications"), ("plan_search", "search_plan"),
        ("approve_plan", "plan_approved"), ("fetch_agent", "fetch_attempts"),
        ("tools", "fetch_attempts"), ("collect_postings", "fetch_attempts"),
        ("broaden", "broaden_log"), ("compute_stats", "stats"),
        ("analyze_batch", "batch_results"), ("merge_skills", "skills"),
        ("assess_outlook", "outlook_signals"), ("write_brief", "brief"),
        ("render_markdown", "brief_markdown"),
    ]  # fmt: skip
    return [node for node, key in checks if values.get(key)]


def counters_from(values: dict[str, Any]) -> dict[str, int]:
    batches = values.get("batch_results") or []
    stats = values.get("stats")
    return {
        "fetched": values.get("total_fetched", 0),
        "unique": len(values.get("postings") or []),
        "relevant": values.get("relevant_count", 0),
        "batches_done": len(batches),
        "batches_total": len(batches) if stats else 0,
    }


class RunManager:
    def __init__(self, graph, conns: list[aiosqlite.Connection] | None = None):
        self.graph = graph
        self.runs: dict[str, RunRecord] = {}
        self._conns = conns or []

    @classmethod
    async def create(cls, state_dir: Path) -> RunManager:
        """Graph with async SQLite checkpointer + store (same files as the CLI)."""
        state_dir.mkdir(parents=True, exist_ok=True)
        ck = await aiosqlite.connect(str(state_dir / "checkpoints-async.sqlite"))
        saver = AsyncSqliteSaver(ck, serde=SERDE)
        await saver.setup()
        # Nodes are sync and call the Store's sync methods from worker threads; the
        # async store's transactions clash there, so use the same sync store as the CLI.
        store = memory.open_store(state_dir / "store.sqlite")
        return cls(build_graph(checkpointer=saver, store=store), [ck])

    async def close(self) -> None:
        for run in self.runs.values():
            if run.task and not run.task.done():
                run.task.cancel()
        for conn in self._conns:
            await conn.close()

    # ------------------------------------------------------------------ events
    def _push(self, run: RunRecord, event: dict[str, Any]) -> None:
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        run.events.append({"id": len(run.events) + 1, "ts": stamp, **event})
        run.changed.set()

    async def _drive(self, run: RunRecord, payload: Any) -> None:
        cfg = {"configurable": {"thread_id": run.thread_id}}
        try:
            async for mode, chunk in self.graph.astream(payload, cfg, stream_mode=STREAM_MODES):
                for event in run.adapter.translate(mode, chunk):
                    self._push(run, event)
            state = await self.graph.aget_state(cfg)
            if state.interrupts:
                run.status = "paused"
            else:
                run.status = "done"
                if state.values.get("brief"):
                    self._push(run, brief_ready_event(state.values["brief"]))
                self._push(run, {"type": "done"})
        except asyncio.CancelledError:
            run.status = "error"
            run.error = "Run cancelled."
            self._push(run, {"type": "error", "message": run.error, "recoverable": True})
        except Exception as exc:  # the graph degrades gracefully; this is a last resort
            run.status = "error"
            run.error = f"{type(exc).__name__}: {exc}"[:500]
            self._push(run, {"type": "error", "message": run.error, "recoverable": True})
        finally:
            run.changed.set()

    def _launch(self, run: RunRecord, payload: Any) -> None:
        run.status = "running"
        run.error = None
        run.task = asyncio.create_task(self._drive(run, payload))

    # ------------------------------------------------------------------ actions
    async def start(self, raw_request: str, user_id: str, plan_approval: bool) -> str:
        thread_id = uuid.uuid4().hex[:12]
        run = RunRecord(thread_id)
        self.runs[thread_id] = run
        self._launch(
            run,
            {
                "raw_request": raw_request,
                "user_id": user_id,
                "thread_id": thread_id,
                "plan_approval": plan_approval,
            },
        )
        return thread_id

    async def _record(self, thread_id: str) -> RunRecord:
        """In-memory record, or one rebuilt from the checkpoint after a restart."""
        if thread_id in self.runs:
            return self.runs[thread_id]
        state = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        if not state.values:
            raise RunNotFound(thread_id)
        run = RunRecord(thread_id)
        if state.interrupts:
            run.status = "paused"
            self._push(run, {"type": "interrupt", "pause": state.interrupts[0].value or {}})
        elif state.values.get("brief"):
            run.status = "done"
            self._push(run, brief_ready_event(state.values["brief"]))
            self._push(run, {"type": "done"})
        else:
            run.status = "error"
            run.error = "The run was interrupted (server restart). Retry to continue."
            self._push(run, {"type": "error", "message": run.error, "recoverable": True})
        run.adapter.counters.update(counters_from(state.values))
        self.runs[thread_id] = run
        return run

    async def resume(self, thread_id: str, *, answers=None, approve=None, plan=None) -> None:
        run = await self._record(thread_id)
        state = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        if run.status == "running" or not state.interrupts:
            raise RunConflict("This run is not waiting for input.")
        pending = state.interrupts[0].value or {}
        kind = pending.get("type")
        if kind == "clarify":
            if answers is None:
                raise ValueError("This pause needs 'answers'.")
            value: Any = [a.strip() for a in answers]
        elif kind == "approve_plan":
            if plan is not None:
                current = pending.get("plan") or {}
                SearchPlan.model_validate({**current, **plan})  # raises ValidationError -> 422
                value = {"edits": plan}
            elif approve:
                value = {"approve": True}
            else:
                raise ValueError("This pause needs 'approve': true or a 'plan'.")
        else:
            raise RunConflict(f"Unknown pause type '{kind}'.")
        self._launch(run, Command(resume=value))

    async def retry(self, thread_id: str) -> None:
        """Continue an errored run from its last checkpoint."""
        run = await self._record(thread_id)
        if run.status != "error":
            raise RunConflict("Only a failed run can be retried.")
        self._push(run, {"type": "progress", "message": "Retrying from the last checkpoint"})
        self._launch(run, None)

    async def cancel(self, thread_id: str) -> None:
        run = await self._record(thread_id)
        if run.status != "running" or not run.task:
            raise RunConflict("This run is not running.")
        run.task.cancel()

    # ------------------------------------------------------------------ reads
    async def snapshot(self, thread_id: str) -> dict[str, Any]:
        run = await self._record(thread_id)
        state = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        values = state.values
        brief = values.get("brief")
        postings = [p.model_dump(mode="json") for p in values.get("postings") or [] if p.relevant]
        live_visited = list(dict.fromkeys(e["node"] for e in run.events if e["type"] == "node_end"))
        return {
            "thread_id": thread_id,
            "status": run.status,
            "error": run.error,
            "raw_request": values.get("raw_request"),
            "plan_approval": bool(values.get("plan_approval")),
            "interrupt": state.interrupts[0].value if state.interrupts else None,
            "counters": counters_from(values) if values else run.adapter.counters,
            "visited": live_visited or visited_nodes(values),
            "clarifications": [q.model_dump() for q in values.get("clarifications") or []],
            "broaden_log": values.get("broaden_log") or [],
            "brief": brief.model_dump(mode="json") if brief else None,
            "postings": postings if brief else [],
            "last_event_id": len(run.events),
        }

    def output_dir(self, values: dict[str, Any]) -> Path | None:
        out = values.get("output_dir")
        return Path(out) if out else None

    async def state_values(self, thread_id: str) -> dict[str, Any]:
        await self._record(thread_id)
        state = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        return state.values

    async def subscribe(self, thread_id: str, last_id: int = 0) -> AsyncIterator[dict[str, Any]]:
        """Yield buffered events after ``last_id``, then live ones, until the run stops.

        The stream closes when the run pauses, finishes or fails. After answering
        a pause the client opens a new stream with ``Last-Event-ID``, so each leg of
        the run is one stream and no connection idles while a human thinks.
        """
        run = await self._record(thread_id)
        index = max(0, last_id)
        while True:
            while index < len(run.events):
                yield run.events[index]
                index += 1
            if run.status in ("done", "error", "paused") and index >= len(run.events):
                return
            run.changed.clear()
            if index < len(run.events):
                continue
            try:
                await asyncio.wait_for(run.changed.wait(), timeout=15)
            except TimeoutError:
                continue  # sse-starlette sends keep-alive pings meanwhile
