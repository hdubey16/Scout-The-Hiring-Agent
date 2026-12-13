"""Shared test fixtures: isolate env, cache, outputs and network from real services."""

from __future__ import annotations

import pytest

from scout import config
from scout.tools import adzuna


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ADZUNA_APP_ID", "test-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test-key")
    monkeypatch.setenv("ADZUNA_CACHE", "0")
    monkeypatch.setenv("ADZUNA_MIN_INTERVAL", "0")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "outputs")
    sleeps: list[float] = []
    monkeypatch.setattr(adzuna, "sleep", sleeps.append)
    yield sleeps
