"""Streamlit UI for the Talent Market Scout.

Run: ``streamlit run app.py``

Streamlit re-executes this whole script on every interaction. That is why
the graph (with its SQLite checkpointer) is cached with ``st.cache_resource``
and the ``thread_id`` lives in ``st.session_state``: after a rerun we pick up
the same paused thread and resume it with ``Command(resume=...)``.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import streamlit as st

# Streamlit Community Cloud: copy secrets into the environment *before*
# importing scout (config/llm read os.environ). Locally, .env is the fallback.
try:
    for _k, _v in st.secrets.items():
        if isinstance(_v, str | int | float):
            os.environ.setdefault(_k, str(_v))
except Exception:  # no secrets.toml: fine, .env is used
    pass

from langgraph.types import Command  # noqa: E402

from scout.cli import preflight  # noqa: E402
from scout.graph import build_graph, default_persistence  # noqa: E402

st.set_page_config(page_title="Talent Market Scout", page_icon="🔎", layout="wide")


@st.cache_resource
def get_graph(plan_approval: bool):
    checkpointer, store = default_persistence()
    return build_graph(checkpointer=checkpointer, store=store, plan_approval=plan_approval)


def _cfg() -> dict:
    return {"configurable": {"thread_id": st.session_state.thread_id}}


def run_graph(graph, payload) -> None:
    """Stream one leg of the run (until it finishes or pauses), showing node progress."""
    with st.status("Working...", expanded=True) as status:
        for update in graph.stream(payload, _cfg(), stream_mode="updates"):
            for node in update:
                if node != "__interrupt__":
                    st.write(f"✓ {node.replace('_', ' ')}")
        snap = graph.get_state(_cfg())
        if snap.interrupts:
            st.session_state.pending = snap.interrupts[0].value
            status.update(label="Waiting for your input", state="running")
        else:
            st.session_state.pending = None
            st.session_state.result = dict(snap.values)
            status.update(label="Brief ready", state="complete")


# --------------------------------------------------------------------------- sidebar
st.title("🔎 Talent Market Scout")
st.caption("Evidence-backed hiring market briefs from live Adzuna postings.")

for key, default in (("thread_id", None), ("pending", None), ("result", None)):
    st.session_state.setdefault(key, default)

with st.sidebar:
    st.subheader("Run")
    user_id = st.text_input("User id (for saved preferences)", value="default")
    plan_approval = st.checkbox("Pause to approve the search plan", value=False)
    if st.session_state.thread_id:
        st.caption(f"thread_id: `{st.session_state.thread_id}`")
    if st.button("New request"):
        st.session_state.update(thread_id=None, pending=None, result=None)
        st.rerun()

if err := preflight():
    st.error(f"Configuration error: {err}")
    st.stop()

graph = get_graph(plan_approval)

# --------------------------------------------------------------------------- request form
if st.session_state.thread_id is None:
    with st.form("request"):
        text = st.text_input("Hiring request", placeholder="e.g. Data Analyst, Bangalore")
        c1, c2, c3 = st.columns(3)
        seniority = c1.selectbox("Seniority", ["any", "intern", "junior", "mid", "senior", "lead"])
        work_mode = c2.selectbox("Work mode", ["any", "remote", "hybrid", "on-site"])
        currency = c3.text_input("Currency (optional)", placeholder="e.g. USD")
        submitted = st.form_submit_button("Build brief", type="primary")
    if submitted and text.strip():
        extras = [
            f"{k}: {v}"
            for k, v in (("seniority", seniority), ("work mode", work_mode), ("currency", currency))
            if v and v != "any"
        ]
        request = text.strip() + (f" ({'; '.join(extras)})" if extras else "")
        st.session_state.thread_id = uuid.uuid4().hex[:12]
        run_graph(
            graph,
            {"raw_request": request, "user_id": user_id, "thread_id": st.session_state.thread_id},
        )
        st.rerun()

# --------------------------------------------------------------------------- interrupts
pending = st.session_state.pending
if pending and pending.get("type") == "clarify":
    st.info(f"I need a little more detail (round {pending.get('round')}).")
    with st.form(f"clarify-{pending.get('round')}"):
        answers = [
            st.text_input(q, key=f"q{pending.get('round')}-{i}")
            for i, q in enumerate(pending["questions"])
        ]
        if st.form_submit_button("Continue", type="primary"):
            run_graph(graph, Command(resume=answers))
            st.rerun()
elif pending and pending.get("type") == "approve_plan":
    st.info("Review the search plan before I fetch postings.")
    plan = pending["plan"]
    with st.form("approve"):
        variants = st.text_area("Title variants (one per line)", "\n".join(plan["title_variants"]))
        days = st.number_input("Max days old", 1, 365, int(plan["max_days_old"]))
        st.caption(f"Location: {plan['where'] or 'whole country'} · country: {plan['country']}")
        if st.form_submit_button("Approve and search", type="primary"):
            edits = {"title_variants": [v.strip() for v in variants.splitlines() if v.strip()],
                     "max_days_old": int(days)}  # fmt: skip
            run_graph(graph, Command(resume={"edits": edits}))
            st.rerun()

# --------------------------------------------------------------------------- result
result = st.session_state.result
if result and result.get("brief_markdown"):
    st.markdown(result["brief_markdown"])
    folder = Path(result["output_dir"])
    cols = st.columns(3)
    for col, (name, mime) in zip(
        cols,
        [
            ("brief.json", "application/json"),
            ("brief.md", "text/markdown"),
            ("postings.csv", "text/csv"),
        ],  # fmt: skip
        strict=True,
    ):
        path = folder / name
        if path.exists():
            col.download_button(f"Download {name}", path.read_bytes(), file_name=name, mime=mime)

with st.expander("How the agent works (graph)"):
    st.code(graph.get_graph().draw_mermaid(), language="mermaid")
