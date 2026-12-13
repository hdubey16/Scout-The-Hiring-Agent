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
    # Tests must not depend on a developer's local .env budget caps.
    monkeypatch.setattr(config, "MAX_TOOL_CALLS_PER_ROUND", 12)
    monkeypatch.setattr(config, "MAX_PAGES_PER_VARIANT", 5)
    monkeypatch.setattr(config, "MIN_RELEVANT", 30)
    monkeypatch.setattr(config, "BATCH_SIZE", 50)
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "outputs")
    sleeps: list[float] = []
    monkeypatch.setattr(adzuna, "sleep", sleeps.append)
    yield sleeps
