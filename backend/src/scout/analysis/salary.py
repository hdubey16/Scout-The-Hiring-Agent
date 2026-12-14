"""Salary normalisation and statistics (pure Python, unit-tested).

Role in the graph: ``compute_stats`` calls ``compute_salary_stats`` on the
relevant postings. Every pay number in the brief comes from here.

Pipeline: drop Adzuna-predicted salaries -> point value (midpoint or the one
bound given) -> detect pay period (text cue, else per-currency plausibility
band) -> annualise -> drop 1.5xIQR outliers -> median / p25 / p75 (only if
at least ``MIN_DISCLOSED_FOR_STATS`` remain).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from scout import config
from scout.schemas import Posting, SalaryStats

# Text cues for the pay period. Order does not matter: if cues for more than
# one period appear, the text is ambiguous and we fall back to the bands.
PERIOD_CUES: dict[str, re.Pattern[str]] = {
    "hourly": re.compile(r"per\s+hour|/\s*h(ou)?r\b|\bhourly\b|\bp/?h\b", re.I),
    "daily": re.compile(r"per\s+day|daily\s+rate|/\s*day\b|\bday\s+rate\b|\bp/?d\b", re.I),
    "monthly": re.compile(r"per\s+month|/\s*month|\bmonthly\b|\bp\.m\.|/\s*mo\b", re.I),
    "annual": re.compile(
        r"per\s+annum|per\s+year|\bp\.a\.|\blpa\b|\bctc\b|/\s*y(ea)?r\b|\bannual(ly)?\b", re.I
    ),
}


def percentile(sorted_vals: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile (same as numpy's default). ``q`` in [0, 1]."""
    if not sorted_vals:
        raise ValueError("empty")
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def point_value(p: Posting) -> float | None:
    """Midpoint of min/max if both exist, else whichever exists."""
    if p.salary_min and p.salary_max:
        lo, hi = sorted((p.salary_min, p.salary_max))
        return (lo + hi) / 2
    return p.salary_min or p.salary_max


def detect_period(value: float, text: str, currency: str) -> tuple[str, str]:
    """Return (period, how) where how is 'text' or 'band'."""
    hits = [period for period, rx in PERIOD_CUES.items() if rx.search(text or "")]
    if len(hits) == 1:
        return hits[0], "text"
    bands = config.PERIOD_BANDS.get(currency, config.PERIOD_BANDS["USD"])
    if value < bands["hourly_max"]:
        return "hourly", "band"
    if value < bands["daily_max"]:
        return "daily", "band"
    if value < bands["monthly_max"]:
        return "monthly", "band"
    return "annual", "band"


def compute_salary_stats(
    relevant: Sequence[Posting], currency: str, requested_currency: str | None = None
) -> tuple[SalaryStats, list[str]]:
    """Compute pay statistics; returns (stats, assumptions to record)."""
    assumptions: list[str] = []
    notes: list[str] = []
    predicted = [p for p in relevant if p.salary_is_predicted and point_value(p)]
    employer = [p for p in relevant if not p.salary_is_predicted and point_value(p)]

    annual: list[float] = []
    converted: dict[str, int] = {}
    for p in employer:
        value = point_value(p)
        assert value is not None
        period, how = detect_period(value, f"{p.title} {p.description}", currency)
        annual.append(value * config.ANNUAL_MULTIPLIER[period])
        if period != "annual":
            converted[f"{period} ({how})"] = converted.get(f"{period} ({how})", 0) + 1

    n_period_converted = sum(converted.values())
    if n_period_converted:
        detail = ", ".join(f"{n} {k}" for k, n in sorted(converted.items()))
        assumptions.append(
            f"Converted {n_period_converted} salaries to annual pay ({detail}) using hourly x2080, "
            "daily x260, monthly x12."
        )

    annual.sort()
    dropped = 0
    if len(annual) >= 4:
        q1, q3 = percentile(annual, 0.25), percentile(annual, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - config.OUTLIER_IQR_K * iqr, q3 + config.OUTLIER_IQR_K * iqr
        kept = [v for v in annual if lo <= v <= hi]
        dropped = len(annual) - len(kept)
        annual = kept
    if dropped:
        notes.append(f"{dropped} salary outliers outside 1.5xIQR were dropped.")

    source_currency: str | None = None
    fx_rate: float | None = None
    want = requested_currency.upper() if requested_currency else None
    if want and want != currency:
        units = config.FX_UNITS_PER_USD
        if want in units and currency in units:
            # Outlier filtering and percentiles are scale-invariant, so converting the
            # final annual values gives the same result as converting every posting.
            fx_rate = units[want] / units[currency]
            annual = [v * fx_rate for v in annual]
            source_currency, currency = currency, want
            assumptions.append(
                f"Salaries were posted in {source_currency} and converted to {want} at "
                f"1 {source_currency} = {fx_rate:.6g} {want} ({config.FX_AS_OF}; "
                "approximate, not a live rate)."
            )
        else:
            assumptions.append(
                f"You asked for {want}; salaries are reported in {currency} (the postings' "
                f"currency) because no reference rate for {want}/{currency} is configured."
            )

    stats = SalaryStats(
        currency=currency,
        source_currency=source_currency,
        fx_rate=round(fx_rate, 8) if fx_rate else None,
        n_disclosed=len(annual),
        n_predicted_excluded=len(predicted),
        n_outliers_dropped=dropped,
        disclosure_share=round(len(employer) / len(relevant), 4) if relevant else 0.0,
        n_period_converted=n_period_converted,
        values=[round(v) for v in annual],
    )
    if predicted:
        notes.append(f"{len(predicted)} Adzuna-estimated salaries were excluded.")
    if len(annual) >= config.MIN_DISCLOSED_FOR_STATS:
        stats = stats.model_copy(
            update={
                "sufficient": True,
                "median": round(percentile(annual, 0.5)),
                "p25": round(percentile(annual, 0.25)),
                "p75": round(percentile(annual, 0.75)),
                "min": round(annual[0]),
                "max": round(annual[-1]),
            }
        )
    else:
        notes.append(
            f"Insufficient disclosed salary data: {len(annual)} employer-posted salaries "
            f"(need at least {config.MIN_DISCLOSED_FOR_STATS})."
        )
    stats.notes = notes
    return stats, assumptions
