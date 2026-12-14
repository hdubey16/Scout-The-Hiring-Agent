"""End-to-end runs through the real CLI entry point with a fake LLM and mocked Adzuna."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scout import cli, config, llm
from scout.tools import adzuna
from tests.fakes import default_responders, install_adzuna, install_model, make_raw
from tests.test_graph import ambiguous_intake


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "STATE_DIR", tmp_path / "state")
    yield
    llm.set_model_factory(None)


def _brief_dir(out: str) -> Path:
    return Path(out.split("Saved to: ")[1].strip().splitlines()[0])


def test_cli_clear_path(monkeypatch, capsys):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=60)
    assert cli.main(["Data Analyst, Bangalore", "--thread-id", "it-clear"]) == 0
    out = capsys.readouterr().out
    assert "I need a little more detail" not in out
    assert "# Talent Market Brief: Data Analyst, Bangalore" in out
    folder = _brief_dir(out)
    assert (folder / "brief.json").exists() and folder.name == "it-clear"


def test_cli_ambiguous_path_resumes_same_thread(monkeypatch, capsys):
    install_model(default_responders(intake=ambiguous_intake, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)
    rc = cli.main(
        [
            "Engineer, Texas",
            "--thread-id",
            "it-amb",
            "--non-interactive",
            "Software engineer|Whole state",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0 and out.count("I need a little more detail") == 1
    brief = json.loads((_brief_dir(out) / "brief.json").read_text())
    qa = brief["run_notes"]["questions_and_answers"]
    assert [q["answer"] for q in qa] == ["Software engineer", "Whole state"]
    assert brief["request"]["role"] == "Software Engineer"


def test_cli_vague_answers_become_assumptions(monkeypatch, capsys):
    def never_clear(m):
        return ambiguous_intake([])

    install_model(default_responders(intake=never_clear, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)
    cli.main(["Engineer, Texas", "--thread-id", "it-vague", "--non-interactive", "dunno|"])
    out = capsys.readouterr().out
    assert out.count("I need a little more detail") == 2  # capped at two rounds
    brief = json.loads((_brief_dir(out) / "brief.json").read_text())
    assert any("Still unclear after 2" in a for a in brief["run_notes"]["assumptions"])


def test_cli_zero_postings(monkeypatch, capsys):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=0)
    cli.main(["Underwater Basket Weaver, Bangalore", "--thread-id", "it-zero"])
    out = capsys.readouterr().out
    brief = json.loads((_brief_dir(out) / "brief.json").read_text())
    assert brief["stats"]["relevant_count"] == 0 and brief["insights"] == []
    assert (
        brief["run_notes"]["fetch_attempts"] == 3
        and len(brief["run_notes"]["broadening_steps"]) == 2
    )
    assert "No relevant" in brief["summary"]


def test_cli_api_failure_lists_errors(monkeypatch, capsys):
    install_model(default_responders())
    install_adzuna(monkeypatch, fail=True)
    assert cli.main(["Data Analyst, Bangalore", "--thread-id", "it-down"]) == 0
    out = capsys.readouterr().out
    brief = json.loads((_brief_dir(out) / "brief.json").read_text())
    assert any("503" in e for e in brief["run_notes"]["errors"])
    # Truthful: an API failure is reported as a failure, not as "no postings found".
    assert "could not be completed" in brief["summary"] and "No relevant" not in brief["summary"]
    assert "Error: search_jobs" in out


def test_cli_bad_keys_message_not_traceback(monkeypatch, capsys):
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    install_model(default_responders())
    assert cli.main(["Data Analyst, Bangalore"]) == 2
    err = capsys.readouterr().err
    assert "Configuration error" in err and "developer.adzuna.com" in err
    assert "Traceback" not in err


def test_cli_missing_llm_key_message(monkeypatch, capsys):
    llm.set_model_factory(None)
    monkeypatch.setenv("LLM_PROVIDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert cli.main(["Data Analyst, Bangalore"]) == 2
    assert "SARVAM_API_KEY is not set" in capsys.readouterr().err


def test_cross_posted_duplicates_are_merged(monkeypatch):
    """Same ad under two ids and repeated across variants -> counted once."""
    install_model(default_responders(variants=["Data Analyst", "Senior Data Analyst"]))

    def fetch_page(**kw):
        base = [make_raw(i) for i in range(40)]
        dup = make_raw(0) | {"id": "other-id-0"}  # cross-post of posting 0
        return {"count": 41, "results": base + [dup]}

    monkeypatch.setattr(adzuna, "fetch_page", fetch_page)
    state, _ = cli.run("Data Analyst, Bangalore", thread_id="it-dupes")
    assert state["total_fetched"] == 82  # 2 variants x 41 raw results
    assert len(state["postings"]) == 40 and state["relevant_count"] == 40


def test_new_request_on_used_thread_is_refused(monkeypatch, capsys):
    install_model(default_responders())
    install_adzuna(monkeypatch, per_query=60)
    assert cli.main(["Data Analyst, Bangalore", "--thread-id", "reuse"]) == 0
    assert cli.main(["Engineer, Texas", "--thread-id", "reuse"]) == 2
    assert "already has a run" in capsys.readouterr().err


def test_placeholder_llm_key_is_reported_as_missing(monkeypatch, capsys):
    llm.set_model_factory(None)
    monkeypatch.setenv("LLM_PROVIDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "your-sarvam-key")
    assert cli.main(["Data Analyst, Bangalore"]) == 2
    assert "SARVAM_API_KEY is not set" in capsys.readouterr().err


def test_llm_outage_at_intake_does_not_ask_a_bogus_country_question(monkeypatch, capsys):
    """Regression: with the model down, intake asked 'which country?' for 'Engineer, Texas'."""
    from langchain_core.exceptions import ModelRateLimitError

    r = default_responders()
    r["IntakeResult"] = lambda m: ModelRateLimitError("429 RESOURCE_EXHAUSTED")
    install_model(r)
    calls = install_adzuna(monkeypatch, per_query=60)
    assert cli.main(["Engineer, Texas", "--thread-id", "it-llm-down"]) == 0
    out = capsys.readouterr().out
    assert "I need a little more detail" not in out  # no pause, no invented question
    brief = json.loads((_brief_dir(out) / "brief.json").read_text())
    assert brief["summary"].startswith("The language model was unavailable")
    assert any("IntakeResult" in e for e in brief["run_notes"]["errors"])
    assert calls == []  # nothing was searched with a country we never resolved


def test_more_than_200_postings_are_batched_and_merged(monkeypatch, capsys):
    """Step 6 edge case: >200 postings -> several parallel Send batches, merged into one brief."""
    install_model(default_responders(target=250))
    install_adzuna(monkeypatch, per_query=250)
    assert cli.main(["Data Analyst, Bangalore", "--thread-id", "it-large"]) == 0
    out = capsys.readouterr().out
    brief = json.loads((_brief_dir(out) / "brief.json").read_text())
    rn = brief["run_notes"]
    assert rn["postings_unique"] > 200
    assert rn["batches_run"] >= 5  # BATCH_SIZE 50 -> at least 5 batches for >200
    assert rn["postings_analysed"] == rn["postings_relevant"] > 200
    assert brief["stats"]["relevant_count"] == rn["postings_relevant"]


def test_llm_rejections_trigger_broadening_and_new_postings_only_are_analysed(monkeypatch, capsys):
    """Regression: title filter passed 59, LLM kept 22, and the run never broadened.

    "Enough postings?" must use the count after the LLM relevance check, and a
    second analysis pass must not re-send postings the LLM already read.
    """
    r = default_responders()
    seen: list[str] = []  # the fake ad text starts "Ref <n>.": unique per posting
    base_extract = r["BatchSkills"]

    def extract(m):
        out = base_extract(m)
        b = json.loads(str(m[-1].content)[str(m[-1].content).index("{") :])
        first_pass = not seen
        for p, item in zip(b["postings"], out["items"], strict=True):
            seen.append(p["description"].split(".")[0])
            if first_pass and int(item["posting_id"][1:]) >= 15:
                item["is_relevant"] = False  # LLM: 25 of 40 are a different role
        return out

    r["BatchSkills"] = extract
    install_model(r)
    install_adzuna(monkeypatch, per_query=lambda kw: 40 if kw.get("where") else 60)
    assert cli.main(["Data Analyst, Bangalore", "--thread-id", "it-llm-thin"]) == 0
    brief = json.loads((_brief_dir(capsys.readouterr().out) / "brief.json").read_text())
    rn = brief["run_notes"]
    assert rn["fetch_attempts"] >= 2 and rn["broadening_steps"]  # it did broaden
    assert len(seen) == len(set(seen))  # nobody analysed twice
    assert rn["postings_relevant"] >= 30
    assert not any(a.startswith("Evidence is thin") for a in rn["assumptions"])
