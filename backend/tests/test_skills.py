"""Skill canonicalisation/counting and the Send-based batch analysis (>200 postings)."""

from __future__ import annotations

import pytest

from scout import llm
from scout.analysis.skills import accept_merges, canonicalise, count_skills, norm_skill
from scout.graph import build_graph
from scout.nodes.analyze import analyze_batch
from scout.schemas import SkillMerge, SkillMerges
from tests.fakes import batch_json, default_responders, install_adzuna, install_model


@pytest.fixture(autouse=True)
def _reset_llm():
    yield
    llm.set_model_factory(None)


def test_norm_skill_keeps_symbols():
    assert norm_skill("  C++ ") == "c++" and norm_skill("C#,") == "c#"
    assert norm_skill(".NET") == ".net" and norm_skill("Power   BI.") == "power bi"


def test_alias_map_and_once_per_posting():
    per = {
        "1": ["postgres", "PostgreSQL", "SQL", "sql", "SQL"],
        "2": ["postgre sql", "MS Excel"],
        "3": ["k8s", "Kubernetes", "excel"],
    }
    canon, variants = canonicalise(per)
    assert canon["1"] == {"PostgreSQL", "SQL"}
    counts = {s.skill: s.posting_count for s in count_skills(canon, variants, {"1", "2", "3"}, 3)}
    assert counts == {"PostgreSQL": 2, "SQL": 1, "Excel": 2, "Kubernetes": 1}
    pg = next(
        s for s in count_skills(canon, variants, {"1", "2", "3"}, 3) if s.skill == "PostgreSQL"
    )
    assert set(pg.variants_merged) == {"postgres", "postgre sql"} and pg.share == round(2 / 3, 4)


def test_irrelevant_postings_not_counted():
    canon, variants = canonicalise({"1": ["SQL"], "2": ["SQL"]})
    assert count_skills(canon, variants, {"1"}, 1)[0].posting_count == 1


def test_accept_merges_never_adds_new_skills():
    merges = SkillMerges(
        merges=[
            SkillMerge(canonical="Tableau Desktop", variants=["tableau desktop app", "Invented"]),
            SkillMerge(canonical="Brand New Skill", variants=["Tableau Desktop"]),
        ]
    )
    mapping, rejected = accept_merges(merges, ["Tableau Desktop", "tableau desktop app"])
    assert mapping == {"tableau desktop app": "Tableau Desktop"}
    assert len(rejected) == 2


def test_llm_merges_applied():
    canon, _ = canonicalise({"1": ["Stakeholder mgmt"], "2": ["stakeholder handling"]},
                            {"stakeholder handling": "Stakeholder mgmt"})  # fmt: skip
    assert canon["2"] == {"Stakeholder mgmt"}


def test_analyze_batch_drops_unknown_ids_and_logs_missing():
    r = default_responders()

    def extract(m):
        b = batch_json(m)
        return {
            "batch_index": b["batch_index"],
            "items": [
                {"posting_id": "a", "skills": ["SQL"]},
                {"posting_id": "ghost", "skills": ["Python"]},
            ],
        }

    r["BatchSkills"] = extract
    install_model(r)
    batch = [{"id": "a", "title": "t", "company": "c", "description": "d"},
             {"id": "b", "title": "t", "company": "c", "description": "d"}]  # fmt: skip
    out = analyze_batch({"batch_index": 0, "batch": batch, "role": "Data Analyst"})
    assert [i.posting_id for i in out["batch_results"][0].items] == ["a"]
    assert any("unknown" in e for e in out["errors"]) and any(
        "1 postings" in e for e in out["errors"]
    )


def test_analyze_batch_failure_returns_empty():
    r = default_responders()
    r["BatchSkills"] = lambda m: {"batch_index": "not-an-int", "items": "nope"}
    install_model(r)
    out = analyze_batch({"batch_index": 3, "batch": [], "role": "x"})
    assert out["batch_results"][0].items == [] and out["batch_results"][0].batch_index == 3
    assert any("batch skipped" in e for e in out["errors"])


def test_more_than_200_postings_batched_with_send(monkeypatch):
    model = install_model(default_responders(target=300))
    install_adzuna(monkeypatch, per_query=230)
    out = build_graph().invoke(
        {"raw_request": "Data Analyst, Bangalore"}, {"configurable": {"thread_id": "t-230"}}
    )
    assert out["relevant_count"] == 230
    assert len(out["batch_results"]) == 5  # ceil(230 / 50)
    assert sorted(b.batch_index for b in out["batch_results"]) == [0, 1, 2, 3, 4]
    assert sum(len(b.items) for b in out["batch_results"]) == 230
    assert model.log.count("BatchSkills") == 5
    top = {s.skill: s.posting_count for s in out["skills"]}
    assert top["SQL"] == 230 and top["Python"] == 230 and top["Excel"] == 115
    assert out["outlook_signals"].label in {"Favourable", "Competitive", "Hard to fill"}


def test_llm_off_role_flags_update_denominators(monkeypatch):
    r = default_responders()
    base_extract = r["BatchSkills"]

    def extract(m):
        out = base_extract(m)
        for item in out["items"][:10]:
            item["is_relevant"] = False
        return out

    r["BatchSkills"] = extract
    install_model(r)
    install_adzuna(monkeypatch, per_query=40)
    out = build_graph().invoke({"raw_request": "x"}, {"configurable": {"thread_id": "t-off"}})
    assert out["relevant_count"] == 30 and out["stats"].relevant_count == 30
    assert out["skills"][0].share <= 1.0
    assert any("different role" in a for a in out["assumptions"])


def test_omitted_skills_key_triggers_retry_not_silent_empty():
    """Regression: Sarvam omitted optional fields; `skills` is now required."""
    r = default_responders()
    attempts = {"n": 0}

    def extract(m):
        attempts["n"] += 1
        b = batch_json(m)
        if attempts["n"] == 1:  # first answer leaves out "skills"
            return {"batch_index": b["batch_index"], "items": [{"posting_id": "a"}]}
        return {"batch_index": b["batch_index"], "items": [{"posting_id": "a", "skills": ["SQL"]}]}

    r["BatchSkills"] = extract
    install_model(r)
    batch = [{"id": "a", "title": "t", "company": "c", "description": "SQL"}]
    out = analyze_batch({"batch_index": 0, "batch": batch, "role": "Data Analyst"})
    assert attempts["n"] == 2 and out["batch_results"][0].items[0].skills == ["SQL"]


def test_llm_merge_and_spelling_share_one_display_name():
    """Regression: 'business intelligence' and 'Business Intelligence' were split."""
    per = {"1": ["business intelligence"], "2": ["Business Intelligence"], "3": ["BI tools"]}
    canon, _ = canonicalise(per, {"bi tools": "Business Intelligence"})
    assert canon["1"] == canon["2"] == canon["3"] and len(canon["1"]) == 1


def test_generic_terms_dropped():
    canon, _ = canonicalise({"1": ["data", "Engineering", "SQL", "system architecture"]})
    assert canon["1"] == {"SQL", "system architecture"}


def test_fan_out_uses_short_ids_and_maps_back(monkeypatch):
    from scout.nodes.analyze import fan_out_batches
    from scout.schemas import ParsedRequest, Posting

    ps = [Posting(id=f"600{i:07d}", title="Data Analyst", description="SQL") for i in range(3)]
    req = ParsedRequest(role="Data Analyst", location="x", country_code="in", location_scope="city")
    send = fan_out_batches({"postings": ps, "request": req})[0]
    assert [p["id"] for p in send.arg["batch"]] == ["p0", "p1", "p2"]
    install_model(default_responders())
    out = analyze_batch(send.arg)
    assert {i.posting_id for i in out["batch_results"][0].items} == {p.id for p in ps}
