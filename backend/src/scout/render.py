"""Markdown, JSON and CSV writers for the brief (pure Python template).

Role in the graph: ``render_markdown`` calls ``render`` and ``write_outputs``.
postings.csv is written next to every brief so each number can be traced
back to real postings.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence
from pathlib import Path

from scout import config
from scout.analysis.salary import detect_period, point_value
from scout.schemas import MarketBrief, Posting

CSV_FIELDS = [
    "id", "title", "company", "location", "created", "salary_min", "salary_max",
    "salary_is_predicted", "salary_period", "salary_annual", "relevant", "relevance_reason",
    "source_query", "url",
]  # fmt: skip


def _money(v: float | None, currency: str) -> str:
    return "n/a" if v is None else f"{currency} {v:,.0f}"


def _pct(x: float) -> str:
    return f"{x:.0%}"


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def render(brief: MarketBrief) -> str:
    r, s, rn = brief.request, brief.stats, brief.run_notes
    out: list[str] = [f"# Talent Market Brief: {r.role}, {r.location}", ""]
    out += ["## Summary", "", brief.summary, ""]
    out += [
        "## Hiring outlook",
        "",
        f"**{brief.hiring_outlook.label}**: {brief.hiring_outlook.reason}",
        "",
    ]

    out += ["## Key insights", ""]
    if brief.insights:
        out += ["| Insight | Category | Confidence | Postings |", "|---|---|---|---|"]
        out += [
            f"| {_cell(i.text)} | {i.category} | {i.confidence} | {i.postings_behind} |"
            for i in brief.insights
        ]
    else:
        out.append("_No insights: there was not enough evidence to support any._")
    out.append("")

    rec = brief.recommendations
    out += ["## Recommendations", "", f"- **Suggested job title:** {rec.job_title}"]
    band = rec.salary_band
    if band and band.low is not None:
        out.append(
            f"- **Salary band:** {_money(band.low, band.currency)} to "
            f"{_money(band.high, band.currency)} ({band.period}); basis: {band.basis}"
        )
    elif band:
        out.append(f"- **Salary band:** not given; {band.basis}")
    if rec.lead_skills:
        out.append(f"- **Lead the JD with:** {', '.join(rec.lead_skills)}")
    out += [f"- JD tip: {t}" for t in rec.jd_tips]
    out += [f"- Next step: {t}" for t in rec.next_steps]
    out.append("")

    out += ["## Market snapshot", ""]
    market = s.adzuna_total_count if s.adzuna_total_count is not None else "n/a"
    out += [
        f"- Relevant postings: **{s.relevant_count}** (unique fetched: {s.total_unique}; "
        f"Adzuna market-wide matches: {market})",
        f"- Posted in last 7 / 14 / 30 days: {_pct(s.recency.share_7d)} / "
        f"{_pct(s.recency.share_14d)} / {_pct(s.recency.share_30d)}",
        f"- Distinct employers: {s.distinct_employers}; top employer share: "
        f"{_pct(s.top_employer_share)}",
        "",
    ]
    if s.top_employers:
        out += ["**Top employers**", "", "| Employer | Postings |", "|---|---|"]
        out += [f"| {_cell(e.name)} | {e.count} |" for e in s.top_employers]
        out.append("")
    if brief.top_skills:
        out += ["**Top skills**", "", "| Skill | Postings | Share |", "|---|---|---|"]
        out += [
            f"| {_cell(k.skill)} | {k.posting_count} | {_pct(k.share)} |"
            for k in brief.top_skills[:10]
        ]
        out.append("")
    sal = s.salary
    if sal:
        out += [
            "**Salary (employer-disclosed, annualised)**",
            "",
            "| Measure | Value |",
            "|---|---|",
        ]
        rows = [
            (
                "Currency / period",
                f"{sal.currency} / {sal.period}"
                + (
                    f" (converted from {sal.source_currency} at 1 {sal.source_currency} = "
                    f"{sal.fx_rate} {sal.currency}; approximate reference rate)"
                    if sal.source_currency and sal.fx_rate
                    else ""
                ),
            ),
            ("Disclosed salaries used", sal.n_disclosed),
            ("Disclosure share", _pct(sal.disclosure_share)),
            ("Adzuna-estimated salaries excluded", sal.n_predicted_excluded),
            ("Period conversions", sal.n_period_converted),
            ("Outliers dropped", sal.n_outliers_dropped),
        ]
        if sal.sufficient:
            rows += [
                ("Median", _money(sal.median, sal.currency)),
                (
                    "p25 to p75",
                    f"{_money(sal.p25, sal.currency)} to {_money(sal.p75, sal.currency)}",
                ),
                (
                    "Min to max",
                    f"{_money(sal.min, sal.currency)} to {_money(sal.max, sal.currency)}",
                ),
            ]
        out += [f"| {k} | {v} |" for k, v in rows]
        out += [f"\n_{n}_" for n in sal.notes]
        out.append("")

    out += ["## Run notes", ""]
    if rn.questions_and_answers:
        out.append("**Questions asked**")
        out += [f"- (round {q.round}) {q.question} → {q.answer}" for q in rn.questions_and_answers]
        out.append("")
    out += [
        f"- Postings fetched / unique / analysed by LLM / relevant (used in stats): "
        f"{rn.postings_fetched} / {rn.postings_unique} / {rn.postings_analysed} / "
        f"{rn.postings_relevant} "
        f"({rn.batches_run} analysis batches)",
        f"- Fetch rounds: {rn.fetch_attempts}",
    ]
    out += [f"- Broadening: {b}" for b in rn.broadening_steps]
    out += [f"- Assumption: {a}" for a in rn.assumptions]
    out += [f"- Error: {e}" for e in rn.errors]
    out += [
        f"- Data source: {rn.data_source}; model: {rn.model_used}; generated "
        f"{rn.generated_at:%Y-%m-%d %H:%M} UTC",
        "",
    ]
    out += [
        "## How to read confidence",
        "",
        f"- **High**: based on {config.CONF_HIGH_MIN_POSTINGS}+ postings (pay: also "
        f"{config.CONF_HIGH_MIN_DISCLOSED}+ disclosed salaries with a tight spread).",
        f"- **Medium**: {config.CONF_MEDIUM_MIN_POSTINGS}-{config.CONF_HIGH_MIN_POSTINGS - 1} "
        "postings, or more postings with mixed evidence.",
        f"- **Low**: fewer than {config.CONF_MEDIUM_MIN_POSTINGS} postings, too few disclosed "
        "salaries, or data from a search widened beyond the requested location.",
        "- Adzuna shows open postings (demand). It does not show how many candidates exist, so "
        "the outlook uses demand-side proxies.",
        "",
    ]
    return "\n".join(out)


def postings_csv(postings: Sequence[Posting], currency: str = "USD") -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    w.writeheader()
    for p in postings:
        row = p.model_dump(mode="json")
        value = point_value(p)
        if value is not None:
            # Same period rule the stats use, so pay can be re-aggregated from this file.
            period, _ = detect_period(value, f"{p.title} {p.description}", currency)
            row["salary_period"] = period
            row["salary_annual"] = round(value * config.ANNUAL_MULTIPLIER[period])
        w.writerow({k: row.get(k) for k in CSV_FIELDS})
    return buf.getvalue()


def skills_csv(posting_skills: dict[str, list[str]]) -> str:
    """One row per relevant posting: its canonical skills (counted once per posting)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["posting_id", "skills"])
    for pid, skills in sorted(posting_skills.items()):
        w.writerow([pid, "; ".join(skills)])
    return buf.getvalue()


def safe_dirname(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:80] or "run"


def write_outputs(
    brief: MarketBrief,
    markdown: str,
    postings: Sequence[Posting],
    thread_id: str,
    posting_skills: dict[str, list[str]] | None = None,
) -> Path:
    out_dir = config.OUTPUT_DIR / safe_dirname(thread_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "brief.json").write_text(brief.model_dump_json(indent=2))
    (out_dir / "brief.md").write_text(markdown)
    sal = brief.stats.salary
    # The CSV holds raw posted values, so period detection uses the postings' own currency.
    currency = (sal.source_currency or sal.currency) if sal else "USD"
    (out_dir / "postings.csv").write_text(postings_csv(postings, currency))
    (out_dir / "skills.csv").write_text(skills_csv(posting_skills or {}))
    return out_dir
