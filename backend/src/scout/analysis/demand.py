"""Demand statistics and assembly of ``MarketStats`` (pure Python, unit-tested).

Role in the graph: ``compute_stats`` calls ``compute_market_stats``; the
result is the only source of numbers the brief writer is allowed to use.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from scout import config
from scout.analysis.salary import compute_salary_stats
from scout.schemas import EmployerCount, MarketStats, Posting, Recency

WORK_MODE_CUES = {
    "remote": re.compile(r"\bremote\b|work from home|\bwfh\b", re.I),
    "hybrid": re.compile(r"\bhybrid\b", re.I),
    "on-site": re.compile(r"\bon[- ]?site\b|\bin[- ]office\b", re.I),
}


def recency(postings: Sequence[Posting], now: datetime) -> Recency:
    dated = [p.created for p in postings if p.created]
    if not dated:
        return Recency()
    dated = [d if d.tzinfo else d.replace(tzinfo=UTC) for d in dated]

    def share(days: int) -> float:
        return round(sum(d >= now - timedelta(days=days) for d in dated) / len(dated), 4)

    return Recency(
        share_7d=share(7), share_14d=share(14), share_30d=share(30),
        newest=max(dated), oldest=min(dated),
    )  # fmt: skip


def employers(postings: Sequence[Posting]) -> tuple[list[EmployerCount], int, float]:
    """Top 10 employers, distinct employer count, and the top employer's share.

    'Unknown' (no company on the ad) is not counted as an employer.
    """
    counts = Counter(p.company for p in postings if p.company and p.company != "Unknown")
    top = [EmployerCount(name=n, count=c) for n, c in counts.most_common(10)]
    top_share = round(top[0].count / len(postings), 4) if top and postings else 0.0
    return top, len(counts), top_share


def work_mode_split(postings: Sequence[Posting]) -> dict[str, int]:
    """Count postings whose title/description mentions a work mode (if any do)."""
    out: Counter[str] = Counter()
    for p in postings:
        text = f"{p.title} {p.description}"
        for mode, rx in WORK_MODE_CUES.items():
            if rx.search(text):
                out[mode] += 1
    return dict(out)


def compute_market_stats(
    *,
    all_postings: Sequence[Posting],
    relevant: Sequence[Posting],
    total_fetched: int,
    market_counts: dict[str, int],
    country: str,
    requested_currency: str | None = None,
    now: datetime | None = None,
) -> tuple[MarketStats, list[str]]:
    """Build MarketStats from relevant postings. Returns (stats, assumptions)."""
    now = now or datetime.now(UTC)
    currency = config.COUNTRY_CURRENCY.get(country, "USD")
    top, distinct, top_share = employers(relevant)
    salary, assumptions = (
        compute_salary_stats(relevant, currency, requested_currency) if relevant else (None, [])
    )
    stats = MarketStats(
        total_fetched=total_fetched,
        total_unique=len(all_postings),
        relevant_count=len(relevant),
        adzuna_total_count=max(market_counts.values()) if market_counts else None,
        recency=recency(relevant, now),
        top_employers=top,
        distinct_employers=distinct,
        top_employer_share=top_share,
        salary=salary,
        work_mode_split=work_mode_split(relevant),
        contract_time_split=dict(Counter(p.contract_time for p in relevant if p.contract_time)),
    )
    return stats, assumptions
