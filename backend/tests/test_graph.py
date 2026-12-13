"""Graph-level tests: clarify interrupt/resume, checkpoint restart, broadening cap."""

from __future__ import annotations

import pytest
from langgraph.types import Command

from scout import config, llm
from scout.cli import run
from scout.graph import build_graph, sqlite_checkpointer
from tests.fakes import default_responders, install_adzuna, install_model


@pytest.fixture(autouse=True)
def _reset_llm():
    yield
    llm.set_model_factory(None)


def ambiguous_intake(m):
    """Unclear until the transcript contains an answer mentioning 'software'."""
    text = "\n".join(str(x.content) for x in m)
    answered = "-> Software" in text or "-> software" in text
    req = {
        "role": "Software Engineer",
        "location": "Texas",
        "country_code": "us",
        "location_scope": "region",
    }
    if answered:
        return {"request": req, "is_clear": True}
    return {
        "request": req,
        "is_clear": False,
        "ambiguities": ["'Engineer' spans several disciplines"],
        "questions": [
            "Which kind of engineer: software, civil, mechanical?",
            "City or whole state?",
        ],
    }


def test_clear_request_runs_without_interrupt(monkeypatch):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=60)
    graph = build_graph()
    cfg = {"configurable": {"thread_id": "t-clear"}}
    out = graph.invoke({"raw_request": "Data Analyst, Bangalore", "user_id": "u"}, cfg)
    assert "__interrupt__" not in out
    assert out["relevant_count"] == 60 and out["fetch_attempts"] == 1
    assert not out.get("clarifications") and out.get("clarify_rounds", 0) == 0


def test_interrupt_and_resume_same_thread(monkeypatch):
    install_model(default_responders(intake=ambiguous_intake, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)
    graph = build_graph()
    cfg = {"configurable": {"thread_id": "t-amb"}}
    out = graph.invoke({"raw_request": "Engineer, Texas", "user_id": "u"}, cfg)
    intr = out["__interrupt__"][0].value
    assert intr["type"] == "clarify" and len(intr["questions"]) == 2 and intr["round"] == 1

    out = graph.invoke(Command(resume=["Software engineer", "Whole state"]), cfg)
    assert "__interrupt__" not in out
    assert out["clarify_rounds"] == 1
    assert [qa.answer for qa in out["clarifications"]] == ["Software engineer", "Whole state"]
    assert out["request"].role == "Software Engineer"


def test_resume_after_restart_with_sqlite(monkeypatch, tmp_path):
    install_model(default_responders(intake=ambiguous_intake, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)
    db = tmp_path / "ck.sqlite"
    first = build_graph(checkpointer=sqlite_checkpointer(db))
    cfg = {"configurable": {"thread_id": "t-restart"}}
    out = first.invoke({"raw_request": "Engineer, Texas"}, cfg)
    assert "__interrupt__" in out
    del first  # simulate the process exiting

    second = build_graph(checkpointer=sqlite_checkpointer(db))
    state, transcript = run(
        None, thread_id="t-restart", graph=second, answers=["software", "whole state"]
    )
    assert state["clarify_rounds"] == 1 and state["relevant_count"] == 60
    assert transcript[0]["answers"] == ["software", "whole state"]


def test_vague_answers_cap_at_two_rounds(monkeypatch):
    def never_clear(m):
        return ambiguous_intake([]) | {"request": ambiguous_intake([])["request"]}

    install_model(default_responders(intake=never_clear, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)
    state, transcript = run("Engineer, Texas", graph=build_graph(), answers=["idk", "", "?", ""])
    assert state["clarify_rounds"] == config.MAX_CLARIFY_ROUNDS == len(transcript)
    assert any("Still unclear after 2" in a for a in state["assumptions"])
    assert any("vague" in qa.answer for qa in state["clarifications"])


def test_broaden_runs_at_most_twice(monkeypatch):
    install_model(default_responders())
    calls = install_adzuna(monkeypatch, per_query=5)
    graph = build_graph()
    out = graph.invoke(
        {"raw_request": "Data Analyst, Bangalore"}, {"configurable": {"thread_id": "t-thin"}}
    )
    assert out["fetch_attempts"] == config.MAX_FETCH_ATTEMPTS
    assert len(out["broaden_log"]) == 2
    assert "Round 2" in out["broaden_log"][0] and "Round 3" in out["broaden_log"][1]
    assert out["location_broadened"] is True
    assert any("Evidence is thin" in a for a in out["assumptions"])
    # Round 3 widened Bangalore to its parent region from Adzuna's area data.
    assert any(c.get("where") == "Karnataka" for c in calls)
    assert any(c.get("max_days_old") == 60 for c in calls)


def test_api_outage_does_not_broaden_or_crash(monkeypatch):
    install_model(default_responders())
    install_adzuna(monkeypatch, fail=True)
    out = build_graph().invoke(
        {"raw_request": "Data Analyst, Bangalore"}, {"configurable": {"thread_id": "t-down"}}
    )
    assert out["fetch_attempts"] == 1 and out["relevant_count"] == 0
    assert any("503" in e for e in out["errors"])


def test_model_failure_seeds_searches(monkeypatch):
    r = default_responders()
    r["search_jobs"] = lambda m: []  # model never calls the tool
    install_model(r)
    calls = install_adzuna(monkeypatch, per_query=40)
    out = build_graph().invoke(
        {"raw_request": "Data Analyst, Bangalore"}, {"configurable": {"thread_id": "t-seed"}}
    )
    assert calls and out["relevant_count"] == 40
    assert any("did not issue searches" in e for e in out["errors"])
