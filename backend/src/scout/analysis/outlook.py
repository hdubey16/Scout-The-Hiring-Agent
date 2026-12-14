"""Hiring-outlook rule and the confidence rule (pure Python, unit-tested).

Role in the graph: ``assess_outlook`` calls ``compute_outlook``; the brief
writer must use its label verbatim. ``confidence_for`` is the deterministic
rule the validator uses to overwrite any confidence the LLM got wrong.

Honesty note: Adzuna only shows demand (open postings). Talent *supply* is
not observed, so "scarcity" here is a proxy (thin results, specialised
skill profile), and the README says so.
"""

from __future__ import annotations

from scout import config
from scout.schemas import Confidence, InsightCategory, MarketStats, OutlookSignals, SkillCount


def compute_outlook(
    stats: MarketStats,
    skills: list[SkillCount],
    *,
    broadening_required: bool,
    location_broadened: bool,
) -> OutlookSignals:
    """Classify the market as Favourable / Competitive / Hard to fill.

    Signals:
      demand       high if >= OUTLOOK_DEMAND_HIGH_MIN_POSTINGS relevant postings and
                   >= OUTLOOK_DEMAND_HIGH_MIN_RECENT14 of them posted in the last 14 days;
                   low if fewer than MIN_RELEVANT.
      competition  high if >= OUTLOOK_COMPETITION_MIN_EMPLOYERS distinct employers and the
                   top employer holds <= OUTLOOK_COMPETITION_MAX_TOP_SHARE (many employers
                   chasing the same profile, none dominant).
      pay pressure high if the disclosed pay spread (p75-p25)/median >=
                   OUTLOOK_PAY_PRESSURE_MIN_SPREAD; unknown without enough salary data.
      specialised  the top 3 skills each appear in >= OUTLOOK_SPECIALISED_TOP3_SHARE of
                   postings (a narrow, demanding profile), or too few postings to tell.
    Rule (first match wins):
      Hard to fill  demand high AND pay pressure high, OR broadening was required AND
                    the profile is specialised.
      Competitive   demand high AND competition high.
      Favourable    otherwise.
    """
    n = stats.relevant_count
    recent14 = stats.recency.share_14d
    salary = stats.salary
    spread = salary.spread if salary and salary.sufficient else None
    disclosure = salary.disclosure_share if salary else 0.0

    if n >= config.OUTLOOK_DEMAND_HIGH_MIN_POSTINGS and recent14 >= (
        config.OUTLOOK_DEMAND_HIGH_MIN_RECENT14
    ):
        demand = "high"
    elif n < config.MIN_RELEVANT:
        demand = "low"
    else:
        demand = "medium"
    competition = (
        "high"
        if stats.distinct_employers >= config.OUTLOOK_COMPETITION_MIN_EMPLOYERS
        and stats.top_employer_share <= config.OUTLOOK_COMPETITION_MAX_TOP_SHARE
        else "low"
    )
    if spread is None:
        pay_pressure = "unknown"
    else:
        pay_pressure = "high" if spread >= config.OUTLOOK_PAY_PRESSURE_MIN_SPREAD else "low"
    top3 = skills[:3]
    specialised = n < config.MIN_RELEVANT or (
        len(top3) == 3 and all(s.share >= config.OUTLOOK_SPECIALISED_TOP3_SHARE for s in top3)
    )

    fired: list[str] = [
        f"demand={demand} ({n} relevant postings, {recent14:.0%} posted in the last 14 days)",
        f"competition={competition} ({stats.distinct_employers} employers, top employer "
        f"{stats.top_employer_share:.0%})",
        f"pay_pressure={pay_pressure}"
        + (f" (p25-p75 spread {spread:.0%} of median)" if spread is not None else ""),
        f"broadening_required={broadening_required}, specialised={specialised}",
    ]
    if n == 0:
        label = "Hard to fill"
        reason = (
            "No relevant postings were found"
            + (" even after broadening" if broadening_required else "")
            + ", so there is no market "
            "evidence; treat this label as a caution, not a measurement."
        )
    elif demand == "high" and pay_pressure == "high":
        label, reason = (
            "Hard to fill",
            (
                f"High, recent demand ({n} postings) with widely spread pay suggests employers are "
                "bidding for this profile."
            ),
        )
    elif broadening_required and specialised:
        label, reason = (
            "Hard to fill",
            (
                f"Only {n} relevant postings even after broadening the search, for a specialised "
                "skill profile: evidence is thin and the role looks niche."
            ),
        )
    elif demand == "high" and competition == "high":
        label, reason = (
            "Competitive",
            (
                f"High, recent demand ({n} postings) spread across {stats.distinct_employers} "
                "employers means many companies are chasing the same candidates."
            ),
        )
    else:
        label, reason = (
            "Favourable",
            (
                f"Demand is {demand} and competition is {competition}"
                + (" (thin evidence after broadening)" if broadening_required else "")
                + "; no strong sign of a hiring squeeze."
            ),
        )
    return OutlookSignals(
        relevant_count=n,
        recent_14d_share=recent14,
        distinct_employers=stats.distinct_employers,
        top_employer_share=stats.top_employer_share,
        pay_spread=round(spread, 4) if spread is not None else None,
        disclosure_share=disclosure,
        broadening_required=broadening_required,
        location_broadened=location_broadened,
        specialised=specialised,
        demand=demand,
        competition=competition,
        pay_pressure=pay_pressure,
        rules_fired=fired,
        label=label,
        reason=reason,
    )


def confidence_for(
    category: InsightCategory,
    postings_behind: int,
    stats: MarketStats | None,
    location_broadened: bool,
) -> tuple[Confidence, str]:
    """Deterministic confidence for an insight.

    High   >= CONF_HIGH_MIN_POSTINGS postings; for pay also >= CONF_HIGH_MIN_DISCLOSED
           disclosed salaries and spread <= CONF_HIGH_MAX_PAY_SPREAD.
    Medium 15-49 postings, or a high count whose pay evidence is mixed / dispersed.
    Low    < 15 postings, or any data from a search broadened beyond the requested location,
           or pay insights without sufficient disclosed salaries.
    """
    salary = stats.salary if stats else None
    if location_broadened:
        return "Low", "Search was broadened beyond the requested location."
    if category == "compensation":
        if not salary or not salary.sufficient:
            n = salary.n_disclosed if salary else 0
            return "Low", (
                f"Only {n} employer-disclosed salaries; a pay range needs at least "
                f"{config.MIN_DISCLOSED_FOR_STATS}."
            )
        n = salary.n_disclosed
        spread = salary.spread
        if n < config.CONF_MEDIUM_MIN_POSTINGS:
            return "Low", (
                f"Only {n} disclosed salaries; Medium needs {config.CONF_MEDIUM_MIN_POSTINGS}."
            )
        if (
            n >= config.CONF_HIGH_MIN_DISCLOSED
            and postings_behind >= config.CONF_HIGH_MIN_POSTINGS
            and spread is not None
            and spread <= config.CONF_HIGH_MAX_PAY_SPREAD
        ):
            return "High", (
                f"{n} disclosed salaries (High needs {config.CONF_HIGH_MIN_DISCLOSED}) with a "
                f"tight pay spread."
            )
        return "Medium", (
            f"{n} disclosed salaries; High needs {config.CONF_HIGH_MIN_DISCLOSED} disclosed, "
            f"{config.CONF_HIGH_MIN_POSTINGS} postings and a pay spread within "
            f"{config.CONF_HIGH_MAX_PAY_SPREAD:.0%} of the median."
        )
    if postings_behind >= config.CONF_HIGH_MIN_POSTINGS:
        return "High", (
            f"Based on {postings_behind} postings (High needs {config.CONF_HIGH_MIN_POSTINGS})."
        )
    if postings_behind >= config.CONF_MEDIUM_MIN_POSTINGS:
        return "Medium", (
            f"Based on {postings_behind} postings; High needs {config.CONF_HIGH_MIN_POSTINGS}."
        )
    return "Low", (
        f"Only {postings_behind} postings; Medium needs {config.CONF_MEDIUM_MIN_POSTINGS}."
    )
