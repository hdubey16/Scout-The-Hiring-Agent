"""Adzuna jobs API: HTTP client, resilience, disk cache, normalisation and the @tool.

Role in the graph: ``search_jobs`` is the only tool bound to the fetch agent.
The model decides *which* queries to run; this module guarantees each query is
safe to run (throttled, retried, cached) and never raises into the graph.

Design: the tool uses LangChain's ``content_and_artifact`` format. The model
sees a one-line summary (counts, how many results are new, errors) while the
full normalised postings ride along in ``ToolMessage.artifact`` for the
``collect_postings`` node. Hundreds of postings never enter the context window.

We only use the /search endpoint as a source of raw postings. Adzuna's
histogram / salary-statistics endpoints and its ``mean`` field are never used.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, Field, ValidationError, field_validator
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from scout import config
from scout.progress import emit
from scout.schemas import Posting


# --------------------------------------------------------------------------- errors
class AdzunaError(RuntimeError):
    """Base error for the jobs API."""


class AdzunaAuthError(AdzunaError):
    """Missing or rejected credentials (401/403)."""


class RetryableHTTPError(AdzunaError):
    """429 or 5xx: worth retrying, possibly after ``retry_after`` seconds."""

    def __init__(self, status: int, retry_after: float | None = None):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.retry_after = retry_after


# --------------------------------------------------------------------------- hooks
# Overridable in tests: the HTTP client factory and the sleep function.
def _default_client() -> httpx.Client:
    return httpx.Client(timeout=config.ADZUNA_TIMEOUT_S)


client_factory: Callable[[], httpx.Client] = _default_client
sleep: Callable[[float], None] = time.sleep

_throttle_lock = threading.Lock()
_last_call = 0.0


def _throttle() -> None:
    """Keep at least ADZUNA_MIN_INTERVAL seconds between live calls (free-tier limits)."""
    global _last_call
    interval = config.env_float("ADZUNA_MIN_INTERVAL", 1.5)
    with _throttle_lock:
        wait = _last_call + interval - time.monotonic()
        if wait > 0:
            sleep(wait)
        _last_call = time.monotonic()


def credentials() -> tuple[str, str]:
    app_id = os.getenv("ADZUNA_APP_ID", "").strip()
    app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
    if not app_id or not app_key or app_id.startswith("your-"):
        raise AdzunaAuthError(
            "ADZUNA_APP_ID / ADZUNA_APP_KEY are not set. Get free keys at "
            "https://developer.adzuna.com and add them to .env."
        )
    return app_id, app_key


# --------------------------------------------------------------------------- cache
def _cache_enabled() -> bool:
    return config.env_bool("ADZUNA_CACHE", True)


def _cache_path(url: str, params: dict[str, Any]):
    public = {k: v for k, v in params.items() if k not in {"app_id", "app_key"}}
    key = hashlib.sha256(json.dumps([url, public], sort_keys=True).encode()).hexdigest()
    return config.CACHE_DIR / f"{key}.json"


def _cache_get(url: str, params: dict[str, Any]) -> dict | None:
    if not _cache_enabled():
        return None
    path = _cache_path(url, params)
    try:
        blob = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if time.time() - blob.get("fetched_at", 0) > config.ADZUNA_CACHE_TTL_S:
        return None
    return blob["data"]


def _cache_put(url: str, params: dict[str, Any], data: dict) -> None:
    if not _cache_enabled():
        return
    path = _cache_path(url, params)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_at": time.time(), "data": data}))


# --------------------------------------------------------------------------- HTTP
def _wait(state: RetryCallState) -> float:
    """Honour Retry-After when the server sends it, else exponential backoff + jitter."""
    exc = state.outcome.exception() if state.outcome else None
    if isinstance(exc, RetryableHTTPError) and exc.retry_after is not None:
        return min(exc.retry_after, 60.0) + random.uniform(0, 0.5)
    return wait_random_exponential(multiplier=1, max=20)(state)


def _get_once(url: str, params: dict[str, Any]) -> dict:
    _throttle()
    with client_factory() as client:
        resp = client.get(url, params=params)
    if resp.status_code in (401, 403):
        raise AdzunaAuthError(
            f"Adzuna rejected the credentials (HTTP {resp.status_code}). "
            "Check ADZUNA_APP_ID / ADZUNA_APP_KEY."
        )
    if resp.status_code == 429 or resp.status_code >= 500:
        ra = resp.headers.get("Retry-After")
        retry_after = float(ra) if ra and ra.replace(".", "", 1).isdigit() else None
        raise RetryableHTTPError(resp.status_code, retry_after)
    if resp.status_code >= 400:
        raise AdzunaError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def get_json(url: str, params: dict[str, Any]) -> dict:
    """GET with cache, throttle and retries. Raises AdzunaError on final failure."""
    cached = _cache_get(url, params)
    if cached is not None:
        return cached
    if config.env_bool("ADZUNA_CACHE_ONLY", False):
        # Cache-only mode (rehearsals): never spend a rate-limited call; misses are real errors.
        raise AdzunaError("cache-only mode (ADZUNA_CACHE_ONLY=1) and no cached response")
    retrying = Retrying(
        retry=retry_if_exception_type(
            (RetryableHTTPError, httpx.TimeoutException, httpx.TransportError)
        ),
        stop=stop_after_attempt(config.ADZUNA_MAX_ATTEMPTS),
        wait=_wait,
        sleep=lambda s: sleep(s),
        reraise=True,
    )
    try:
        data = retrying(_get_once, url, params)
    except httpx.TimeoutException as exc:
        raise AdzunaError(f"timed out after {config.ADZUNA_MAX_ATTEMPTS} attempts") from exc
    except httpx.TransportError as exc:
        raise AdzunaError(f"network error: {exc!r}") from exc
    except RetryableHTTPError as exc:
        raise AdzunaError(
            f"{exc} after {config.ADZUNA_MAX_ATTEMPTS} attempts (rate limit or server error)"
        ) from exc
    _cache_put(url, params, data)
    return data


def fetch_page(
    *,
    what: str,
    where: str | None,
    country: str,
    page: int = 1,
    max_days_old: int = 30,
    title_only: bool = False,
    distance_km: int | None = None,
) -> dict:
    """Fetch one page of raw Adzuna results."""
    app_id, app_key = credentials()
    params: dict[str, Any] = {
        "app_id": app_id,
        "app_key": app_key,
        "results_per_page": config.RESULTS_PER_PAGE,
        "max_days_old": max_days_old,
        "sort_by": "date",
        "content-type": "application/json",
    }
    # title_only matches words in the title only: higher precision, lower recall.
    params["title_only" if title_only else "what"] = what
    if where:
        params["where"] = where
    if distance_km:
        params["distance"] = distance_km
    url = config.ADZUNA_BASE_URL.format(country=country.lower(), page=page)
    return get_json(url, params)


# --------------------------------------------------------------------------- normalise
def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _num(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def clean_url(url: str) -> str:
    """Drop utm_* tracking params: Adzuna puts the caller's app_id in utm_source."""
    if not url:
        return ""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    return urlunsplit(parts._replace(query=urlencode(query)))


def normalise(raw: dict, source_query: str) -> Posting:
    """Map one raw Adzuna result to a ``Posting``. Missing fields become None/''."""
    company = (raw.get("company") or {}).get("display_name") or "Unknown"
    loc = raw.get("location") or {}
    return Posting(
        id=str(raw.get("id", "")),
        title=(raw.get("title") or "").strip(),
        company=company.strip(),
        location=loc.get("display_name") or "",
        area=list(loc.get("area") or []),
        created=_parse_dt(raw.get("created")),
        description=raw.get("description") or "",
        salary_min=_num(raw.get("salary_min")),
        salary_max=_num(raw.get("salary_max")),
        # Adzuna sends "1"/"0" strings (sometimes ints); "1" = Adzuna's own estimate.
        salary_is_predicted=str(raw.get("salary_is_predicted", "0")) == "1",
        contract_time=raw.get("contract_time"),
        contract_type=raw.get("contract_type"),
        url=clean_url(raw.get("redirect_url") or ""),
        category=(raw.get("category") or {}).get("label"),
        source_query=source_query,
    )


# --------------------------------------------------------------------------- tool
class SearchJobsInput(BaseModel):
    """Arguments the model chooses for one Adzuna search."""

    what: str = Field(description="Job title / keywords to search, e.g. 'Data Analyst'.")
    where: str | None = Field(
        default=None, description="Location, e.g. 'Bangalore'. Null to search the whole country."
    )
    country: str = Field(description="Adzuna country code in lower case, e.g. 'in', 'us', 'gb'.")
    page: int = Field(default=1, ge=1, description="Results page, starting at 1 (50 per page).")
    max_days_old: int = Field(default=30, ge=1, le=365, description="Only postings this recent.")
    title_only: bool = Field(
        default=False, description="True to match keywords against job titles only (precise)."
    )
    distance_km: int | None = Field(
        default=None, description="Search radius in km around 'where'. Null for Adzuna default."
    )
    # Injected by ToolNode from graph state; hidden from the model's schema.
    state: Annotated[dict, InjectedState] = Field(default_factory=dict)

    @field_validator("where", "distance_km", mode="before")
    @classmethod
    def _null_strings(cls, v):
        """Some models send the string "null"/"none" instead of JSON null."""
        if isinstance(v, str) and v.strip().lower() in {"", "null", "none"}:
            return None
        return v


def _seen_ids(state: dict) -> set[str]:
    """Posting ids already collected, plus ids in this round's earlier tool results."""
    seen = {p.id for p in state.get("postings", []) or []}
    for msg in state.get("messages", []) or []:
        if isinstance(msg, ToolMessage) and isinstance(msg.artifact, dict):
            seen.update(p["id"] for p in msg.artifact.get("postings", []))
    return seen


@tool("search_jobs", args_schema=SearchJobsInput, response_format="content_and_artifact")
def search_jobs(
    what: str,
    country: str,
    where: str | None = None,
    page: int = 1,
    max_days_old: int = 30,
    title_only: bool = False,
    distance_km: int | None = None,
    state: dict | None = None,
) -> tuple[str, dict]:
    """Search live job postings on Adzuna (50 per page, newest first).

    Returns a short summary: total market matches, results on this page and how
    many are new (not seen in earlier calls). Paginate only while new results arrive.
    """
    query = {
        "what": what,
        "where": where,
        "country": country.lower(),
        "page": page,
        "max_days_old": max_days_old,
        "title_only": title_only,
        "distance_km": distance_km,
    }
    label = f"what='{what}' where='{where or country}' page={page}"
    artifact: dict[str, Any] = {"query": query, "count": None, "postings": [], "error": None}

    if country.lower() not in config.SUPPORTED_COUNTRIES:
        artifact["error"] = f"country '{country}' is not supported by Adzuna"
        return f"ERROR {label}: {artifact['error']}. Do not retry this country.", artifact
    if page > config.MAX_PAGES_PER_VARIANT:
        artifact["error"] = f"page cap reached (max {config.MAX_PAGES_PER_VARIANT} per query)"
        return f"ERROR {label}: {artifact['error']}. Try a different query instead.", artifact

    try:
        data = fetch_page(
            what=what,
            where=where,
            country=country,
            page=page,
            max_days_old=max_days_old,
            title_only=title_only,
            distance_km=distance_km,
        )
    except AdzunaError as exc:
        # Never raise: the model and graph continue with partial data.
        artifact["error"] = str(exc)
        emit(f"Search for '{what}' (page {page}) failed: {exc}", error=True)
        return f"ERROR {label}: {exc}. Continue with other queries or stop.", artifact

    postings = []
    skipped = 0
    for raw in data.get("results", []) or []:
        try:
            postings.append(normalise(raw, source_query=what))
        except (ValidationError, TypeError, AttributeError, ValueError):
            skipped += 1  # one malformed record must not sink the page; counted and reported
    artifact["skipped"] = skipped
    seen = _seen_ids(state or {})
    new = sum(1 for p in postings if p.id not in seen)
    artifact["count"] = data.get("count")
    artifact["postings"] = [p.model_dump(mode="json") for p in postings]
    more = "more pages likely" if len(postings) >= config.RESULTS_PER_PAGE else "last page"
    summary = (
        f"OK {label}: market total={data.get('count', 'n/a')}, "
        f"results on page={len(postings)}, new={new}, {more}."
        + (f" Skipped {skipped} malformed records." if skipped else "")
    )
    emit(
        f"Fetched page {page} for '{what}': {len(postings)} results, {new} new",
        query=what,
        page=page,
        results=len(postings),
        new=new,
    )
    return summary, artifact
