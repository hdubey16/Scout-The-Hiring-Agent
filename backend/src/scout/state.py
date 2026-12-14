"""Graph state schema and its reducers.

Role in the graph: ``AgentState`` is the single shared record every node reads
from and writes partial updates to. LangGraph merges each update into the
state field by field; fields with an ``Annotated[..., reducer]`` are merged by
that reducer instead of being overwritten. The checkpointer persists this
whole dict after every step, which is what lets a paused run resume.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Sequence
from typing import Annotated, Any, NotRequired, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from scout.schemas import (
    QA,
    BatchSkills,
    MarketBrief,
    MarketStats,
    OutlookSignals,
    ParsedRequest,
    Posting,
    SearchPlan,
    SkillCount,
)

_PUNCT = re.compile(r"[^a-z0-9 ]+")


def posting_fingerprint(p: Posting) -> str:
    """Secondary dedupe key: lower-cased, punctuation-free title|company|location.

    Catches the same ad cross-posted under different Adzuna ids.
    """

    def norm(s: str) -> str:
        return " ".join(_PUNCT.sub(" ", (s or "").lower()).split())

    return f"{norm(p.title)}|{norm(p.company)}|{norm(p.location)}"


def template_fingerprint(p: Posting) -> str | None:
    """Third key: the same ad text posted by one employer in several cities.

    Real runs showed one employer posting an identical ad in 12 Texas cities,
    which inflated skill and salary counts. Unknown employers or empty text are
    not matched, to avoid merging genuinely different ads.
    """
    if not p.description.strip() or p.company in ("", "Unknown"):
        return None
    norm = lambda s: " ".join(_PUNCT.sub(" ", s.lower()).split())  # noqa: E731
    return f"{norm(p.company)}|{norm(p.title)}|{norm(p.description)[:200]}"


# relevance_reason set when the LLM judges a title-matched posting a different role.
LLM_OFF_ROLE = "LLM: not the requested role"


def dedupe_postings(
    existing: Sequence[Posting] | None, new: Sequence[Posting | dict[str, Any]] | None
) -> list[Posting]:
    """Reducer for ``postings``: merge by Adzuna id, then by fingerprint.

    * Same id  -> replace in place (lets nodes re-emit a posting with updated
      relevance flags without creating a duplicate).
    * Same fingerprint (title|company|location) or same template
      (company|title|first 200 chars of text), different id -> cross-posted
      duplicate, dropped.
    * Otherwise -> appended.
    Order is preserved so outputs are deterministic.
    """
    merged = list(existing or [])
    by_id = {p.id: i for i, p in enumerate(merged)}
    prints = {posting_fingerprint(p): p.id for p in merged}
    prints |= {t: p.id for p in merged if (t := template_fingerprint(p))}
    for item in new or []:
        p = item if isinstance(item, Posting) else Posting.model_validate(item)
        if p.id in by_id:
            merged[by_id[p.id]] = p
            continue
        fp, tp = posting_fingerprint(p), template_fingerprint(p)
        if fp in prints or (tp and tp in prints):
            continue
        by_id[p.id] = len(merged)
        prints[fp] = p.id
        if tp:
            prints[tp] = p.id
        merged.append(p)
    return merged


def max_merge(existing: dict[str, int] | None, new: dict[str, int] | None) -> dict[str, int]:
    """Reducer for ``market_counts``: keep the largest count seen per query."""
    out = dict(existing or {})
    for k, v in (new or {}).items():
        out[k] = max(out.get(k, 0), v)
    return out


class AgentState(TypedDict, total=False):
    """Everything the Talent Market Scout knows about one run (one thread_id)."""

    # --- input & clarification ------------------------------------------------
    raw_request: str
    """The user's original request text, never modified."""
    request: ParsedRequest
    """Structured reading of the request (role, location, country, seniority...).
    Rewritten by ``intake`` each time it runs, so it always reflects the latest answers."""
    pending_questions: list[str]
    """1-3 questions intake wants asked. Empty means 'no need to pause'."""
    clarifications: Annotated[list[QA], operator.add]
    """Append-only log of every question asked and answer given (feeds run notes)."""
    clarify_rounds: int
    """How many times we paused to ask; capped at config.MAX_CLARIFY_ROUNDS."""

    # --- planning --------------------------------------------------------------
    search_plan: SearchPlan
    """Title variants, location, country, recency window, keywords. Broaden rewrites it."""
    plan_approval: bool
    """Input flag: pause after planning so the user can approve or edit the plan."""
    plan_approved: bool
    """True once the optional plan-approval pause accepted the plan."""

    # --- fetching --------------------------------------------------------------
    messages: Annotated[list[AnyMessage], add_messages]
    """Chat history of the tool-calling fetch agent only; cleared at each new round."""
    postings: Annotated[list[Posting], dedupe_postings]
    """All unique postings collected so far (dedupe-merge reducer)."""
    total_fetched: int
    """Raw postings returned by the API across all calls, before dedupe."""
    market_counts: Annotated[dict[str, int], max_merge]
    """Adzuna's market-wide 'count' per query (demand signal, not used as a statistic)."""
    relevant_count: int
    """Postings passing the deterministic relevance filter (and later the LLM check)."""
    fetch_attempts: int
    """Fetch rounds completed: 1 initial + up to 2 broadenings."""
    broaden_log: Annotated[list[str], operator.add]
    """Human-readable record of each broadening step."""
    location_broadened: bool
    """True if broadening widened the location beyond what the user asked for."""

    # --- analysis --------------------------------------------------------------
    stats: MarketStats
    """Deterministically computed demand and pay statistics (pure Python)."""
    batch_results: Annotated[list[BatchSkills], operator.add]
    """Per-batch LLM skill extraction, appended in parallel by Send-spawned tasks."""
    skills: list[SkillCount]
    """Merged, canonicalised skill counts (unique postings per skill), top 20."""
    posting_skills: dict[str, list[str]]
    """Canonical skills per relevant posting id; exported as skills.csv for verification."""
    outlook_signals: OutlookSignals
    """Inputs and result of the deterministic hiring-outlook rule."""

    # --- output ----------------------------------------------------------------
    brief: MarketBrief
    """Final structured brief (validated)."""
    brief_markdown: str
    """Rendered Markdown version of the brief."""
    output_dir: str
    """Folder where brief.json / brief.md / postings.csv were written."""

    # --- bookkeeping -----------------------------------------------------------
    assumptions: Annotated[list[str], operator.add]
    """Every assumption the agent made (append-only); shown in run notes."""
    errors: Annotated[list[str], operator.add]
    """Non-fatal errors (API failures, LLM retries); shown in run notes."""
    user_id: str
    """Key for long-term preferences in the LangGraph Store."""
    thread_id: str
    """Copy of the run's thread id, used to name the output folder."""


class BatchInput(TypedDict):
    """Private payload sent to each ``analyze_batch`` task via ``Send``."""

    batch_index: int
    batch: list[dict[str, str]]
    role: str
    id_map: NotRequired[dict[str, str]]  # local id -> Adzuna id
