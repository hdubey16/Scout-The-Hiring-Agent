"""Headless Streamlit test: request -> clarify interrupt -> resume -> brief + downloads."""

from __future__ import annotations

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from scout import config, llm
from tests.fakes import default_responders, install_adzuna, install_model
from tests.test_graph import ambiguous_intake

APP = str(Path(__file__).resolve().parents[2] / "frontend" / "app.py")


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "STATE_DIR", tmp_path / "state")
    st.cache_resource.clear()
    yield
    llm.set_model_factory(None)
    st.cache_resource.clear()


def _button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


def _input(at: AppTest, label: str):
    return next(t for t in at.text_input if t.label == label)


def test_streamlit_clarify_and_resume(monkeypatch):
    install_model(default_responders(intake=ambiguous_intake, location="Texas", country="us"))
    install_adzuna(monkeypatch, per_query=60)

    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    _input(at, "Hiring request").input("Engineer, Texas")
    _button(at, "Build brief").click().run()
    assert not at.exception
    thread_id = at.session_state.thread_id
    assert at.session_state.pending["type"] == "clarify"
    questions = at.session_state.pending["questions"]
    assert {t.label for t in at.text_input} >= set(questions)

    _input(at, questions[0]).input("Software engineer")
    _input(at, questions[1]).input("Whole state")
    _button(at, "Continue").click().run()
    assert not at.exception
    assert at.session_state.thread_id == thread_id  # resumed the same thread
    assert at.session_state.pending is None
    md = "\n".join(m.value for m in at.markdown)
    assert "Talent Market Brief: Software Engineer, Texas" in md
    result = at.session_state.result
    assert [qa.answer for qa in result["clarifications"]] == ["Software engineer", "Whole state"]


def test_streamlit_shows_config_error(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_KEY")
    install_model(default_responders())
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert at.error and "ADZUNA" in at.error[0].value
