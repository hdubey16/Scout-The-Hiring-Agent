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
