"""Adzuna client + tool: success, 429-then-success, timeout, 401, cache, normalisation."""

from __future__ import annotations

import httpx
import pytest

from scout import config
from scout.tools import adzuna

RAW = {
    "id": "111",
    "title": "Senior Data Analyst",
    "company": {"display_name": "Acme"},
    "location": {"display_name": "Bangalore, Karnataka", "area": ["India", "Karnataka"]},
    "created": "2026-12-10T08:00:00Z",
    "description": "SQL and Power BI",
    "salary_min": 1200000,
    "salary_max": 1800000,
    "salary_is_predicted": "1",
    "redirect_url": "https://example.test/1",
    "category": {"label": "IT Jobs"},
}


def _install(monkeypatch, handler):
    calls = []

    def wrapped(request: httpx.Request):
        calls.append(request)
        return handler(request, len(calls))

    monkeypatch.setattr(
        adzuna, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(wrapped))
    )
    return calls


def _call(**kw):
    args = {"what": "Data Analyst", "where": "Bangalore", "country": "in", "state": {}} | kw
    msg = adzuna.search_jobs.invoke(
        {"type": "tool_call", "name": "search_jobs", "id": "1", "args": args}
    )
    return msg.content, msg.artifact


def test_success_normalises_and_summarises(monkeypatch):
    calls = _install(
        monkeypatch, lambda r, n: httpx.Response(200, json={"count": 1234, "results": [RAW]})
    )
    content, artifact = _call()
    assert content.startswith("OK") and "market total=1234" in content and "new=1" in content
    assert artifact["count"] == 1234
    p = artifact["postings"][0]
    assert p["company"] == "Acme" and p["salary_is_predicted"] is True
    params = calls[0].url.params
    assert params["what"] == "Data Analyst" and params["sort_by"] == "date"
    assert params["results_per_page"] == "50"


def test_new_count_uses_injected_state(monkeypatch):
    _install(monkeypatch, lambda r, n: httpx.Response(200, json={"count": 1, "results": [RAW]}))
    seen = adzuna.normalise(RAW, "x")
    content, _ = _call(state={"postings": [seen], "messages": []})
    assert "new=0" in content


def test_429_then_success_respects_retry_after(monkeypatch, _isolated_env):
    def handler(r, n):
        if n == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, json={"count": 1, "results": [RAW]})

    calls = _install(monkeypatch, handler)
    content, _ = _call()
    assert content.startswith("OK") and len(calls) == 2
    assert any(s >= 3 for s in _isolated_env), "should sleep at least Retry-After seconds"


def test_timeout_returns_error_summary_not_exception(monkeypatch):
    def handler(r, n):
        raise httpx.ReadTimeout("slow", request=r)

    calls = _install(monkeypatch, handler)
    content, artifact = _call()
    assert content.startswith("ERROR") and "timed out" in content
    assert artifact["postings"] == [] and artifact["error"]
    assert len(calls) == config.ADZUNA_MAX_ATTEMPTS


def test_5xx_exhausts_retries(monkeypatch):
    calls = _install(monkeypatch, lambda r, n: httpx.Response(503))
    content, _ = _call()
    assert "ERROR" in content and len(calls) == config.ADZUNA_MAX_ATTEMPTS


def test_401_is_clear_and_not_retried(monkeypatch):
    calls = _install(monkeypatch, lambda r, n: httpx.Response(401))
    content, _ = _call()
    assert "rejected the credentials" in content and len(calls) == 1


def test_missing_keys_message(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID")
    with pytest.raises(adzuna.AdzunaAuthError, match="developer.adzuna.com"):
        adzuna.credentials()


def test_unsupported_country_and_page_cap(monkeypatch):
    calls = _install(monkeypatch, lambda r, n: httpx.Response(200, json={}))
    content, _ = _call(country="jp")
    assert "not supported" in content
    content, _ = _call(page=config.MAX_PAGES_PER_VARIANT + 1)
    assert "page cap" in content
    assert calls == []


def test_cache_avoids_second_call(monkeypatch):
    monkeypatch.setenv("ADZUNA_CACHE", "1")
    calls = _install(
        monkeypatch, lambda r, n: httpx.Response(200, json={"count": 1, "results": [RAW]})
    )
    _call()
    _call()
    assert len(calls) == 1


def test_title_only_and_distance_params(monkeypatch):
    calls = _install(
        monkeypatch, lambda r, n: httpx.Response(200, json={"count": 0, "results": []})
    )
    _call(title_only=True, distance_km=50)
    params = calls[0].url.params
    assert params["title_only"] == "Data Analyst" and "what" not in params
    assert params["distance"] == "50"


def test_model_schema_hides_injected_state():
    props = adzuna.search_jobs.tool_call_schema.model_json_schema()["properties"]
    assert "state" not in props and {"what", "country", "page"} <= set(props)


def test_null_strings_from_model_are_coerced(monkeypatch):
    """Regression: Sarvam sent distance_km="null", which failed validation."""
    calls = _install(
        monkeypatch, lambda r, n: httpx.Response(200, json={"count": 0, "results": []})
    )
    content, _ = _call(distance_km="null", where="None")
    assert content.startswith("OK")
    params = calls[0].url.params
    assert "distance" not in params and "where" not in params


def test_cache_only_mode_never_calls_api(monkeypatch):
    monkeypatch.setenv("ADZUNA_CACHE", "1")
    monkeypatch.setenv("ADZUNA_CACHE_ONLY", "1")
    calls = _install(
        monkeypatch, lambda r, n: httpx.Response(200, json={"count": 1, "results": [RAW]})
    )
    content, _ = _call()
    assert "cache-only" in content and calls == []
    monkeypatch.setenv("ADZUNA_CACHE_ONLY", "0")
    _call()  # fills the cache
    monkeypatch.setenv("ADZUNA_CACHE_ONLY", "1")
    assert _call()[0].startswith("OK") and len(calls) == 1


def test_redirect_url_drops_tracking_params_with_app_id():
    """Regression: utm_source carried our ADZUNA_APP_ID into postings.csv."""
    raw = RAW | {
        "redirect_url": "https://www.adzuna.in/details/1?utm_medium=api&utm_source=abc123&x=1"
    }
    assert adzuna.normalise(raw, "q").url == "https://www.adzuna.in/details/1?x=1"


def test_malformed_records_are_counted_not_silently_dropped(monkeypatch):
    bad = {
        "id": "x",
        "title": None,
        "created": "not-a-date",
        "salary_min": "abc",
        "company": "oops",
    }
    _install(
        monkeypatch, lambda r, n: httpx.Response(200, json={"count": 2, "results": [RAW, bad]})
    )
    content, artifact = _call()
    assert len(artifact["postings"]) == 1 and artifact["skipped"] == 1
    assert "Skipped 1 malformed" in content
