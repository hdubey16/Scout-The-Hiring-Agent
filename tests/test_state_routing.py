"""Dedupe reducer, routing functions and the relevance filter."""

from __future__ import annotations

from langchain_core.messages import ToolMessage

from scout import config
from scout.analysis.relevance import is_relevant
from scout.routing import route_after_fetch, route_after_intake
from scout.schemas import ParsedRequest, Posting, SearchPlan
from scout.state import dedupe_postings, max_merge


def P(id, title="Data Analyst", company="Acme", location="Pune", **kw):
    return Posting(id=id, title=title, company=company, location=location, **kw)


PLAN = SearchPlan(
    title_variants=["Data Analyst", "Senior Data Analyst"],
    where="Pune",
    country="in",
    exclude_keywords=["civil"],
    include_keywords=["analytics"],
    rationale="t",
)
REQ_IN = ParsedRequest(role="Data Analyst", location="Pune", country_code="in")


# --- reducer ------------------------------------------------------------------
def test_dedupe_by_id_replaces_in_place():
    out = dedupe_postings([P("1"), P("2", company="Beta")], [P("1", relevant=False)])
    assert [p.id for p in out] == ["1", "2"] and out[0].relevant is False


def test_dedupe_by_fingerprint_drops_cross_posts():
    out = dedupe_postings([P("1", title="Data Analyst!")], [P("9", title="data  analyst")])
    assert [p.id for p in out] == ["1"]


def test_dedupe_accepts_dicts_and_none():
    out = dedupe_postings(None, [P("1").model_dump(mode="json"), P("2", company="X")])
    assert len(out) == 2 and all(isinstance(p, Posting) for p in out)


def test_max_merge():
    assert max_merge({"a": 5}, {"a": 3, "b": 1}) == {"a": 5, "b": 1}


# --- routing ------------------------------------------------------------------
def test_route_after_intake():
    assert route_after_intake({"pending_questions": ["q"], "clarify_rounds": 0}) == "clarify"
    assert route_after_intake({"pending_questions": ["q"], "clarify_rounds": 2}) == "plan_search"
    assert route_after_intake({"pending_questions": [], "clarify_rounds": 0}) == "plan_search"


def test_route_after_fetch_broadens_until_cap():
    base = {"request": REQ_IN, "relevant_count": 3}
    assert route_after_fetch(base | {"fetch_attempts": 1}) == "broaden"
    assert route_after_fetch(base | {"fetch_attempts": 2}) == "broaden"
    assert (
        route_after_fetch(base | {"fetch_attempts": config.MAX_FETCH_ATTEMPTS}) == "compute_stats"
    )


def test_route_after_fetch_enough():
    state = {"request": REQ_IN, "relevant_count": config.MIN_RELEVANT, "fetch_attempts": 1}
    assert route_after_fetch(state) == "compute_stats"


def test_route_after_fetch_skips_broaden_for_unsupported_country_or_outage():
    jp = REQ_IN.model_copy(update={"country_code": "jp"})
    assert (
        route_after_fetch({"request": jp, "relevant_count": 0, "fetch_attempts": 1})
        == "compute_stats"
    )
    failed = ToolMessage("ERROR", tool_call_id="1", artifact={"error": "timeout", "postings": []})
    state = {"request": REQ_IN, "relevant_count": 0, "fetch_attempts": 1, "messages": [failed]}
    assert route_after_fetch(state) == "compute_stats"


# --- relevance ----------------------------------------------------------------
def test_relevance_rules():
    assert is_relevant(P("1", title="Sr. Data Analysts - SQL"), PLAN)[0]
    assert is_relevant(P("2", title="Marketing Analytics Lead"), PLAN)[0]
    assert not is_relevant(P("3", title="Civil Data Analyst"), PLAN)[0]
    assert not is_relevant(P("4", title="Data Engineer"), PLAN)[0]
    assert not is_relevant(P("5", title="Senior Data Analyst"), PLAN, "intern")[0]
    assert not is_relevant(P("6", title="Data Analyst Intern"), PLAN, "senior")[0]
