"""Deterministic analysis: salary normalisation, demand stats, outlook and confidence."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from scout.analysis.demand import compute_market_stats, employers, recency
from scout.analysis.outlook import compute_outlook, confidence_for
from scout.analysis.salary import compute_salary_stats, detect_period, percentile, point_value
from scout.schemas import MarketStats, Posting, Recency, SalaryStats, SkillCount

NOW = datetime(2026, 12, 13, tzinfo=UTC)


def P(i, lo=None, hi=None, predicted=False, desc="", title="Data Analyst", company=None, age=1):
    return Posting(
        id=str(i),
        title=title,
        company=company or f"Co{i}",
        salary_min=lo,
        salary_max=hi,
        salary_is_predicted=predicted,
        description=desc,
        created=NOW - timedelta(days=age),
    )


# --- salary -------------------------------------------------------------------
def test_point_value_midpoint_or_single_bound():
    assert point_value(P(1, 100, 200)) == 150
    assert point_value(P(1, 200, 100)) == 150
    assert point_value(P(1, None, 90)) == 90
    assert point_value(P(1)) is None


def test_percentile_linear():
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert percentile([10], 0.75) == 10


def test_detect_period_text_cue_beats_band():
    assert detect_period(40, "paid per hour", "USD") == ("hourly", "text")
    assert detect_period(1_500_000, "12-18 LPA", "INR") == ("annual", "text")
    assert detect_period(4000, "", "GBP") == ("monthly", "band")
    assert detect_period(400, "", "USD") == ("daily", "band")
    assert detect_period(85_000, "", "USD") == ("annual", "band")
    # conflicting cues -> fall back to band
    assert detect_period(85_000, "per hour ... per annum", "USD") == ("annual", "band")


def test_hourly_and_monthly_are_annualised_and_logged():
    ps = [P(i, 50, 60, desc="per hour") for i in range(3)] + [
        P(10 + i, 6000, 6000, desc="per month") for i in range(3)
    ]
    stats, assumptions = compute_salary_stats(ps, "USD")
    assert stats.n_period_converted == 6 and stats.n_disclosed == 6
    assert stats.min == 72000 and stats.max == 55 * 2080
    assert any("Converted 6 salaries" in a for a in assumptions)


def test_predicted_salaries_excluded_and_counted():
    ps = [P(i, 90_000, 110_000) for i in range(6)] + [P(99, 500_000, 600_000, predicted=True)]
    stats, _ = compute_salary_stats(ps, "USD")
    assert stats.n_predicted_excluded == 1 and stats.n_disclosed == 6
    assert stats.median == 100_000 and stats.max == 100_000
    assert stats.disclosure_share == round(6 / 7, 4)


def test_missing_salaries_lower_disclosure_share():
    ps = [P(i, 90_000, 110_000) for i in range(5)] + [P(i + 50) for i in range(5)]
    stats, _ = compute_salary_stats(ps, "USD")
    assert stats.disclosure_share == 0.5 and stats.sufficient


def test_outliers_dropped():
    ps = [P(i, 100_000 + i * 1000, 100_000 + i * 1000) for i in range(10)] + [
        P(99, 2_000_000, 2_000_000)
    ]
    stats, _ = compute_salary_stats(ps, "USD")
    assert stats.n_outliers_dropped == 1 and stats.max < 200_000
    assert any("outliers" in n for n in stats.notes)


def test_fewer_than_five_disclosed_is_insufficient():
    ps = [P(i, 90_000, 110_000) for i in range(4)]
    stats, _ = compute_salary_stats(ps, "USD")
    assert not stats.sufficient and stats.median is None and stats.n_disclosed == 4
    assert any("Insufficient" in n for n in stats.notes)


def test_requested_currency_converts_with_a_stated_dated_rate():
    """Asked for USD on Indian postings: figures in USD, rate recorded and explained."""
    from scout import config

    ps = [P(i, 900_000 + i * 50_000, 1_100_000 + i * 50_000) for i in range(8)]
    base, _ = compute_salary_stats(ps, "INR")
    usd, assumptions = compute_salary_stats(ps, "INR", requested_currency="usd")
    rate = config.FX_UNITS_PER_USD["USD"] / config.FX_UNITS_PER_USD["INR"]
    assert (usd.currency, usd.source_currency, usd.fx_rate) == ("USD", "INR", round(rate, 8))
    for key in ("median", "p25", "p75"):
        assert abs(getattr(usd, key) - getattr(base, key) * rate) <= 1
    assert (usd.n_disclosed, usd.disclosure_share) == (base.n_disclosed, base.disclosure_share)
    assert any("converted to USD" in a and "not a live rate" in a for a in assumptions)


def test_requested_currency_without_a_rate_is_reported_not_guessed():
    ps = [P(i, 900_000, 1_100_000) for i in range(5)]
    stats, assumptions = compute_salary_stats(ps, "INR", requested_currency="JPY")
    assert (stats.currency, stats.fx_rate) == ("INR", None)
    assert any("no reference rate" in a for a in assumptions)


def test_inr_monthly_band():
    stats, _ = compute_salary_stats([P(i, 50_000, 70_000) for i in range(5)], "INR")
    assert stats.median == 60_000 * 12


# --- demand -------------------------------------------------------------------
def test_recency_shares():
    ps = [P(1, age=1), P(2, age=10), P(3, age=20), P(4, age=40)]
    r = recency(ps, NOW)
    assert (r.share_7d, r.share_14d, r.share_30d) == (0.25, 0.5, 0.75)
    assert r.newest == NOW - timedelta(days=1)


def test_employers_top_share_ignores_unknown():
    ps = [P(1, company="A"), P(2, company="A"), P(3, company="B"), P(4, company="Unknown")]
    top, distinct, share = employers(ps)
    assert top[0].name == "A" and top[0].count == 2 and distinct == 2 and share == 0.5


def test_market_stats_assembly():
    ps = [P(i, 90_000, 110_000, desc="remote role") for i in range(6)]
    stats, _ = compute_market_stats(
        all_postings=ps + [P(77)],
        relevant=ps,
        total_fetched=10,
        market_counts={"a|b": 300, "c|d": 120},
        country="us",
        now=NOW,
    )
    assert stats.total_unique == 7 and stats.relevant_count == 6
    assert stats.adzuna_total_count == 300 and stats.salary.currency == "USD"
    assert stats.work_mode_split == {"remote": 6}


def test_market_stats_zero_postings():
    stats, assumptions = compute_market_stats(
        all_postings=[], relevant=[], total_fetched=0, market_counts={}, country="in"
    )
    assert stats.relevant_count == 0 and stats.salary is None and assumptions == []


# --- outlook ------------------------------------------------------------------
def _stats(n, recent14=0.6, employers=40, top_share=0.05, spread=None):
    salary = None
    if spread is not None:
        salary = SalaryStats(
            currency="USD", n_disclosed=40, sufficient=True, median=100,
            p25=100 - spread * 50, p75=100 + spread * 50, disclosure_share=0.5,
        )  # fmt: skip
    return MarketStats(
        relevant_count=n, recency=Recency(share_14d=recent14),
        distinct_employers=employers, top_employer_share=top_share, salary=salary,
    )  # fmt: skip


SK = [SkillCount(skill=s, posting_count=10, share=0.2) for s in "abc"]


@pytest.mark.parametrize(
    "stats,skills,broaden,label",
    [
        (_stats(150, spread=0.8), SK, False, "Hard to fill"),
        (_stats(150, spread=0.3), SK, False, "Competitive"),
        (_stats(150, employers=10, top_share=0.4, spread=0.3), SK, False, "Favourable"),
        (_stats(12), SK, True, "Hard to fill"),
        (_stats(50, recent14=0.2), SK, False, "Favourable"),
        (_stats(0), [], True, "Hard to fill"),
    ],
)
def test_outlook_rule(stats, skills, broaden, label):
    out = compute_outlook(stats, skills, broadening_required=broaden, location_broadened=False)
    assert out.label == label and out.reason and len(out.rules_fired) == 4


# --- confidence ---------------------------------------------------------------
def test_confidence_thresholds():
    s = _stats(100, spread=0.3)
    assert confidence_for("demand", 60, s, False)[0] == "High"
    assert confidence_for("demand", 20, s, False)[0] == "Medium"
    assert confidence_for("demand", 5, s, False)[0] == "Low"
    assert confidence_for("demand", 200, s, True)[0] == "Low"  # broadened location
    assert confidence_for("compensation", 60, s, False)[0] == "High"
    assert confidence_for("compensation", 60, _stats(100, spread=0.9), False)[0] == "Medium"
    assert confidence_for("compensation", 60, _stats(100), False)[0] == "Low"  # no salary


def test_confidence_reason_names_the_threshold_actually_applied():
    """Regression: a brief said pay 'fails the requirement of at least 30 disclosed salaries'
    when the pay-range minimum is 5. Reasons now come from code and name the real bar."""
    from scout import config

    thin = MarketStats(relevant_count=22, salary=SalaryStats(currency="USD", n_disclosed=3))
    level, why = confidence_for("compensation", 3, thin, False)
    assert level == "Low"
    assert f"at least {config.MIN_DISCLOSED_FOR_STATS}" in why and "30" not in why
    level, why = confidence_for("demand", 22, thin, False)
    assert level == "Medium" and f"High needs {config.CONF_HIGH_MIN_POSTINGS}" in why
