"""Brief writing: validator, confidence overwrite, fallbacks, zero data, output files."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scout import llm
from scout.graph import build_graph
from scout.validate import allowed_values, find_numbers, unsupported_numbers
from tests.fakes import data_json, default_responders, install_adzuna, install_model


@pytest.fixture(autouse=True)
def _reset_llm():
    yield
    llm.set_model_factory(None)


def _run(monkeypatch, responders, per_query=60, thread="t", request="Data Analyst, Bangalore"):
    install_model(responders)
    install_adzuna(monkeypatch, per_query=per_query)
    return build_graph().invoke(
        {"raw_request": request, "thread_id": thread, "user_id": "u1"},
        {"configurable": {"thread_id": thread}},
    )


# --- validator unit tests -----------------------------------------------------
def test_find_numbers_units():
    nums = find_numbers("Median INR 12,34,567 (12.3 lakh), 42% of 230 postings, 1.2M, 85k")
    assert [(v, u) for _, v, u in nums] == [
        (1234567, ""), (12.3, "lakh"), (42, "%"), (230, ""), (1.2, "m"), (85, "k"),
    ]  # fmt: skip


def test_unsupported_numbers():
    allowed = allowed_values({"relevant": 230, "share": 0.4231, "median": 1_234_567})
    ok = "230 postings; 42% recent; median 12.3 lakh, about 1.23M, last 14 days"
    assert unsupported_numbers(ok, allowed) == []
    assert unsupported_numbers("about 999 postings and 77%", allowed) == ["999", "77%"]


# --- graph-level --------------------------------------------------------------
def test_clear_path_writes_traceable_outputs(monkeypatch):
    out = _run(monkeypatch, default_responders(), thread="clear")
    brief = out["brief"]
    folder = Path(out["output_dir"])
    assert {f.name for f in folder.iterdir()} == {
        "brief.json", "brief.md", "postings.csv", "skills.csv",
    }  # fmt: skip
    skill_rows = list(csv.DictReader((folder / "skills.csv").open()))
    assert len(skill_rows) == 60 and all(r["skills"] for r in skill_rows)
    salary_rows = [
        r for r in csv.DictReader((folder / "postings.csv").open()) if r["salary_annual"]
    ]
    assert salary_rows and all(r["salary_period"] == "annual" for r in salary_rows)
    md = (folder / "brief.md").read_text()
    for heading in ["# Talent Market Brief: Data Analyst, Bangalore", "## Summary",
                    "## Hiring outlook", "## Key insights", "## Recommendations",
                    "## Market snapshot", "## Run notes", "## How to read confidence"]:  # fmt: skip
        assert heading in md
    assert md.index("## Summary") < md.index("## Hiring outlook") < md.index("## Key insights")
    data = json.loads((folder / "brief.json").read_text())
    assert data["hiring_outlook"]["label"] == out["outlook_signals"].label
    rows = list(csv.DictReader((folder / "postings.csv").open()))
    relevant_rows = [r for r in rows if r["relevant"] == "True"]
    assert len(relevant_rows) == brief.stats.relevant_count == 60
    # every insight has a confidence, postings count and evidence ids that exist in the CSV
    ids = {r["id"] for r in rows}
    for ins in brief.insights:
        assert ins.confidence in {"High", "Medium", "Low"} and ins.postings_behind > 0
        assert set(ins.evidence_posting_ids) <= ids
    band = brief.recommendations.salary_band
    assert band.low == brief.stats.salary.p25 and "employer-disclosed" in band.basis
    assert brief.run_notes.postings_analysed == 60 and brief.run_notes.batches_run == 2


def test_confidence_is_recomputed_not_trusted(monkeypatch):
    r = default_responders()
    base = r["BriefDraft"]

    def overclaim(m):
        d = base(m)
        for i in d["insights"]:
            i["confidence"] = "Low"  # model under/over-states
        return d

    r["BriefDraft"] = overclaim
    out = _run(monkeypatch, r, thread="conf")
    demand = next(i for i in out["brief"].insights if i.category == "demand")
    assert demand.postings_behind == 60 and demand.confidence == "High"


def test_hallucinated_numbers_retry_then_drop(monkeypatch):
    r = default_responders()
    base = r["BriefDraft"]
    calls = {"n": 0}

    def hallucinate(m):
        calls["n"] += 1
        d = base(m)
        d["insights"].append(
            {"text": "Salaries grew 37.5% last year across 9999 firms.", "category": "compensation",
             "confidence": "High", "postings_behind": 60, "confidence_reason": "x"}
        )  # fmt: skip
        d["summary"] = "There are 4321 openings."
        return d

    r["BriefDraft"] = hallucinate
    out = _run(monkeypatch, r, thread="halluc")
    brief = out["brief"]
    assert calls["n"] == 2  # first draft + one feedback retry
    assert all("9999" not in i.text for i in brief.insights)
    assert "4321" not in brief.summary and "60" in brief.summary
    assert any("dropped insight" in e for e in brief.run_notes.errors)


def test_malformed_llm_output_falls_back_then_degrades(monkeypatch):
    r = default_responders()
    r["BriefDraft"] = lambda m: {"summary": 5}  # never valid
    fallback = default_responders()
    fallback["BriefDraft"] = lambda m: {"summary": None}
    install_model(r, fallback=fallback)
    install_adzuna(monkeypatch, per_query=60)
    out = build_graph().invoke(
        {"raw_request": "x", "thread_id": "bad"}, {"configurable": {"thread_id": "bad"}}
    )
    brief = out["brief"]
    errs = brief.run_notes.errors
    assert any("BriefDraft primary attempt 3" in e for e in errs)
    assert any("BriefDraft fallback attempt 1" in e for e in errs)
    assert any("deterministic brief" in e for e in errs)
    assert brief.insights and "60 relevant" in brief.summary


def test_fallback_model_used_when_primary_breaks(monkeypatch):
    r = default_responders()
    r["BriefDraft"] = lambda m: {"nope": 1}
    install_model(r, fallback=default_responders())
    install_adzuna(monkeypatch, per_query=60)
    out = build_graph().invoke(
        {"raw_request": "x", "thread_id": "fb"}, {"configurable": {"thread_id": "fb"}}
    )
    assert "deterministic" not in " ".join(out["brief"].run_notes.errors)
    assert out["brief"].summary == "We analysed 60 relevant postings."


def test_zero_postings_still_produces_honest_brief(monkeypatch):
    r = default_responders()
    out = _run(monkeypatch, r, per_query=0, thread="zero")
    brief = out["brief"]
    assert out["fetch_attempts"] == 3 and brief.stats.relevant_count == 0
    assert brief.insights == [] and "No relevant" in brief.summary
    assert brief.recommendations.next_steps and brief.recommendations.salary_band is None
    assert brief.hiring_outlook.label == "Hard to fill"
    assert "no market evidence" in brief.hiring_outlook.reason
    md = out["brief_markdown"]
    assert "No insights" in md and "Evidence is thin" in md


def test_unsupported_country_explained(monkeypatch):
    def intake(m):
        return {
            "request": {
                "role": "Data Analyst",
                "location": "Tokyo",
                "country_code": "jp",
                "location_scope": "city",
            },
            "is_clear": True,
        }

    r = default_responders(intake=intake)
    install_model(r)
    calls = install_adzuna(monkeypatch)
    graph = build_graph()
    cfg = {"configurable": {"thread_id": "jp"}}
    out = graph.invoke({"raw_request": "Data Analyst, Tokyo"}, cfg)
    assert "country" in out["__interrupt__"][0].value["questions"][-1].lower()
    from langgraph.types import Command

    out = graph.invoke(Command(resume=["Japan only"]), cfg)
    out = graph.invoke(Command(resume=["Japan"]), cfg)
    assert calls == []  # never called the API for an unsupported country
    assert "does not cover" in out["brief"].summary
    assert any("No supported country" in a for a in out["assumptions"])


def test_brief_writer_never_sees_raw_postings(monkeypatch):
    seen = {}
    r = default_responders()
    base = r["BriefDraft"]

    def spy(m):
        seen["data"] = data_json(m)
        return base(m)

    r["BriefDraft"] = spy
    _run(monkeypatch, r, thread="spy")
    blob = json.dumps(seen["data"])
    assert "example.test" not in blob and "Must know SQL" not in blob
    assert set(seen["data"]) >= {"demand", "salary", "top_skills", "outlook", "assumptions"}


def test_rate_limit_is_not_retried_and_falls_back(monkeypatch):
    """Regression: a daily-quota 429 was retried 3 times on the same model."""
    from langchain_core.exceptions import ModelRateLimitError

    calls = {"n": 0}
    r = default_responders()

    def quota(m):
        calls["n"] += 1
        return ModelRateLimitError("429 RESOURCE_EXHAUSTED: quota exceeded")

    r["BriefDraft"] = quota
    install_model(r, fallback=default_responders())
    install_adzuna(monkeypatch, per_query=60)
    out = build_graph().invoke(
        {"raw_request": "x", "thread_id": "rl"}, {"configurable": {"thread_id": "rl"}}
    )
    assert calls["n"] == 1  # primary tried once, then straight to the fallback model
    assert out["brief"].summary == "We analysed 60 relevant postings."
    errs = out["brief"].run_notes.errors
    assert any("quota or rate limit reached (HTTP 429); trying the fallback" in e for e in errs)
    assert all(len(e) < 200 for e in errs)  # one readable line, no provider dump


def test_independent_verifier_passes_on_a_fresh_export(monkeypatch):
    """scripts/verify_brief.py recomputes every check from the export, with no skips."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "verify_brief", Path(__file__).resolve().parents[1] / "scripts" / "verify_brief.py"
    )
    vb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vb)
    out = _run(monkeypatch, default_responders(), per_query=60, thread="verify")
    report = vb.verify(Path(out["output_dir"]))
    assert report.fails == 0, report.lines
    assert not [line for line in report.lines if "SKIP" in line], report.lines
    assert any("salary median" in line for line in report.lines)
