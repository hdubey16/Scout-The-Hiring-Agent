"""Builds and compiles the Talent Market Scout StateGraph.

This is the one file that shows the whole agent: nodes, normal edges, and the
two conditional edges (clarify-or-skip, enough-or-fetch-again). Persistence
is injected: a checkpointer (per-run memory, enables interrupt/resume) and a
Store (per-user memory across runs).
"""

from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore
from pydantic import BaseModel

from scout import config, memory, schemas
from scout.nodes.analyze import (
    analyze_batch,
    assess_outlook,
    compute_stats,
    fan_out_batches,
    merge_skills,
)
from scout.nodes.brief import render_markdown, save_preferences, write_brief
from scout.nodes.fetch import broaden, collect_postings, fetch_agent
from scout.nodes.intake import clarify, intake
from scout.nodes.plan import approve_plan, plan_search
from scout.routing import (
    route_after_analysis,
    route_after_fetch,
    route_after_intake,
    route_after_plan,
)
from scout.state import AgentState
from scout.tools.adzuna import search_jobs

# Explicitly allow our Pydantic state types through the checkpoint
# deserializer (LangGraph 1.x warns on, and will later block, unknown types).
_SCHEMA_TYPES = [
    obj
    for _, obj in inspect.getmembers(schemas, inspect.isclass)
    if issubclass(obj, BaseModel) and obj.__module__ == schemas.__name__
]
SERDE = JsonPlusSerializer(allowed_msgpack_modules=_SCHEMA_TYPES)


def sqlite_checkpointer(path: Path) -> SqliteSaver:
    """Checkpointer that survives process restarts (CLI --thread-id, Streamlit reruns)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    saver = SqliteSaver(conn, serde=SERDE)
    saver.setup()
    return saver


def memory_checkpointer() -> InMemorySaver:
    return InMemorySaver(serde=SERDE)


def build_graph(
    *,
    checkpointer: Any | None = None,
    store: BaseStore | None = None,
):
    """Assemble and compile the graph.

    The optional plan-approval pause is chosen per run (``state["plan_approval"]``)
    by a conditional edge, so one compiled graph serves every request and a
    paused run resumes correctly after a server restart.
    """
    g = StateGraph(AgentState)

    g.add_node("intake", intake)
    g.add_node("clarify", clarify)
    g.add_node("plan_search", plan_search)
    g.add_node("fetch_agent", fetch_agent)
    g.add_node("tools", ToolNode([search_jobs]))
    g.add_node("collect_postings", collect_postings)
    g.add_node("broaden", broaden)
    g.add_node("compute_stats", compute_stats)
    # Takes its private Send payload (BatchInput), which add_node's type hints can't express.
    g.add_node("analyze_batch", analyze_batch)  # type: ignore[arg-type]
    g.add_node("merge_skills", merge_skills)
    g.add_node("assess_outlook", assess_outlook)
    g.add_node("write_brief", write_brief)
    g.add_node("render_markdown", render_markdown)
    g.add_node("save_preferences", save_preferences)

    g.add_edge(START, "intake")
    # Conditional edge #1: ask the user, or carry on.
    g.add_conditional_edges("intake", route_after_intake, ["clarify", "plan_search"])
    g.add_edge("clarify", "intake")
    g.add_node("approve_plan", approve_plan)
    # Conditional edge #3 (optional pause): approve the plan, or fetch straight away.
    g.add_conditional_edges("plan_search", route_after_plan, ["approve_plan", "fetch_agent"])
    g.add_edge("approve_plan", "fetch_agent")
    # Agent loop: tools_condition routes to "tools" while the model calls tools.
    g.add_conditional_edges(
        "fetch_agent", tools_condition, {"tools": "tools", END: "collect_postings"}
    )
    g.add_edge("tools", "fetch_agent")
    # Conditional edge #2: enough evidence, or broaden and fetch again.
    g.add_conditional_edges(
        "collect_postings",
        route_after_fetch,
        {"broaden": "broaden", "compute_stats": "compute_stats"},
    )
    g.add_edge("broaden", "fetch_agent")
    # Map-reduce: Send one analyze_batch task per batch; merge once all finish.
    g.add_conditional_edges("compute_stats", fan_out_batches, ["analyze_batch", "merge_skills"])
    g.add_edge("analyze_batch", "merge_skills")
    # Conditional edge #2b: after the LLM relevance check, still too few? Broaden again
    # (same retry cap). Only postings not yet analysed are sent on the next pass.
    g.add_conditional_edges(
        "merge_skills",
        route_after_analysis,
        {"broaden": "broaden", "assess_outlook": "assess_outlook"},
    )
    g.add_edge("assess_outlook", "write_brief")
    g.add_edge("write_brief", "render_markdown")
    g.add_edge("render_markdown", "save_preferences")
    g.add_edge("save_preferences", END)

    return g.compile(
        checkpointer=checkpointer or memory_checkpointer(),
        store=store if store is not None else InMemoryStore(),
    )


def default_persistence() -> tuple[SqliteSaver, BaseStore]:
    """SQLite checkpointer + store under .scout/ (shared by CLI and Streamlit)."""
    return (
        sqlite_checkpointer(config.STATE_DIR / "checkpoints.sqlite"),
        memory.open_store(config.STATE_DIR / "store.sqlite"),
    )
