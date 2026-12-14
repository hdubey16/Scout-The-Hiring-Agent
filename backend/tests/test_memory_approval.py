"""Optional plan-approval pause and long-term preference memory (Store)."""

from __future__ import annotations

import pytest
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from scout import llm, memory
from scout.graph import build_graph
from tests.fakes import default_responders, install_adzuna, install_model


@pytest.fixture(autouse=True)
def _reset_llm():
    yield
    llm.set_model_factory(None)


def test_plan_approval_pause_with_edits(monkeypatch):
    install_model(default_responders())
    calls = install_adzuna(monkeypatch, per_query=60)
    graph = build_graph()
    cfg = {"configurable": {"thread_id": "approve"}}
    out = graph.invoke({"raw_request": "Data Analyst, Bangalore", "plan_approval": True}, cfg)
    intr = out["__interrupt__"][0].value
    assert intr["type"] == "approve_plan" and intr["plan"]["title_variants"] == ["Data Analyst"]
    assert calls == []  # nothing fetched before approval

    edits = {"title_variants": ["Data Analyst", "BI Analyst"], "max_days_old": 14, "country": "gb"}
    out = graph.invoke(Command(resume={"edits": edits}), cfg)
    plan = out["search_plan"]
    assert plan.title_variants == ["Data Analyst", "BI Analyst"] and plan.max_days_old == 14
    assert plan.country == "in"  # country edits are ignored: Python pins it
    assert out["plan_approved"] and {c["what"] for c in calls} == {"Data Analyst", "BI Analyst"}


def test_plan_approval_rejects_invalid_edits(monkeypatch):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=60)
    graph = build_graph()
    cfg = {"configurable": {"thread_id": "approve-bad"}}
    graph.invoke({"raw_request": "x", "plan_approval": True}, cfg)
    out = graph.invoke(Command(resume={"edits": {"max_days_old": "soon"}}), cfg)
    assert out["search_plan"].max_days_old == 30
    assert any("Plan edits rejected" in e for e in out["errors"])


def test_plan_approval_off_by_default(monkeypatch):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=60)
    from scout.routing import route_after_plan

    assert route_after_plan({}) == "fetch_agent"
    assert route_after_plan({"plan_approval": True}) == "approve_plan"
    out = build_graph().invoke({"raw_request": "x"}, {"configurable": {"thread_id": "no-ap"}})
    assert "__interrupt__" not in out and not out.get("plan_approved")


def test_preferences_persist_across_threads(monkeypatch):
    store = InMemoryStore()

    def intake_with_currency(currency):
        def f(m):
            return {
                "request": {"role": "Data Analyst", "location": "Bangalore", "country_code": "in",
                            "location_scope": "city", "currency": currency},
                "is_clear": True,
            }  # fmt: skip

        return f

    install_model(default_responders(intake=intake_with_currency("USD")))
    install_adzuna(monkeypatch, per_query=60)
    build_graph(store=store).invoke(
        {"raw_request": "Data Analyst, Bangalore in USD", "user_id": "u1"},
        {"configurable": {"thread_id": "run-1"}},
    )
    assert memory.load_prefs(store, "u1")["currency"] == "USD"

    install_model(default_responders(intake=intake_with_currency(None)))
    out = build_graph(store=store).invoke(
        {"raw_request": "Data Analyst, Bangalore", "user_id": "u1"},
        {"configurable": {"thread_id": "run-2"}},
    )
    assert out["request"].currency == "USD"
    assert any("saved currency preference" in a for a in out["assumptions"])
    # INR market data is never converted with an invented rate
    # The remembered USD preference now converts INR postings (rate recorded).
    assert (out["stats"].salary.currency, out["stats"].salary.source_currency) == ("USD", "INR")
    assert any("converted to USD" in a for a in out["assumptions"])
    assert memory.load_prefs(store, "someone-else") == {}


def test_sqlite_store_roundtrip(tmp_path):
    store = memory.open_store(tmp_path / "s.sqlite")
    memory.save_prefs(store, "u", {"currency": "GBP"})
    again = memory.open_store(tmp_path / "s.sqlite")
    assert memory.load_prefs(again, "u")["currency"] == "GBP"


def test_null_string_currency_is_ignored():
    """Regression: the model returned currency "NULL", which was saved and re-applied."""
    from scout.schemas import ParsedRequest

    r = ParsedRequest(
        role="x", location="y", country_code="NULL", location_scope="city", currency="null"
    )
    assert r.currency is None and r.country_code is None
    store = InMemoryStore()
    store.put(("preferences", "u"), "prefs", {"currency": "NULL", "last_location": "Pune"})
    assert memory.load_prefs(store, "u") == {"last_location": "Pune"}
