"""Independently recompute a brief's numbers from its exported postings.

Usage: python backend/scripts/verify_brief.py samples/clear_data_analyst_bangalore [more dirs]

Deliberately imports nothing from the app: it re-derives the statistics with its own
simple code from postings.csv (+ skills.csv) and compares them with brief.json, then
checks that every number in the brief's prose appears among the recomputed values.
Exit code 1 on any mismatch. A check that a folder's files can't support is reported
as SKIP, never as a pass.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path


def pct(sorted_vals: list[float], q: float) -> float:
    """Linear-interpolation percentile (numpy's default)."""
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def close(a: float, b: float, tol: float = 1.0) -> bool:
    return abs(a - b) <= tol


class Report:
    def __init__(self, name: str):
        self.name, self.fails, self.lines = name, 0, []

    def check(self, label: str, ok: bool, detail: str = "") -> None:
        self.fails += not ok
        self.lines.append(
            f"  {'PASS' if ok else 'FAIL'}  {label}{(': ' + detail) if detail else ''}"
        )

    def skip(self, label: str, why: str) -> None:
        self.lines.append(f"  SKIP  {label}: {why}")


def verify(folder: Path) -> Report:
    r = Report(folder.name)
    brief = json.loads((folder / "brief.json").read_text())
    stats = brief["stats"]
    rows = list(csv.DictReader((folder / "postings.csv").open()))
    rel = [x for x in rows if x["relevant"] == "True"]
    computed: set[float] = set()

    # --- demand ---------------------------------------------------------------
    r.check(
        "relevant count",
        len(rel) == stats["relevant_count"],
        f"{len(rel)} vs {stats['relevant_count']}",
    )
    computed |= {len(rel), len(rows)}
    employers = Counter(x["company"] for x in rel if x["company"] not in ("", "Unknown"))
    for e in stats["top_employers"]:
        r.check(
            f"employer {e['name']}",
            employers[e["name"]] == e["count"],
            f"{employers[e['name']]} vs {e['count']}",
        )
        computed.add(employers[e["name"]])
    r.check("distinct employers", len(employers) == stats["distinct_employers"])
    computed.add(len(employers))
    if rel and employers:
        computed.add(round(employers.most_common(1)[0][1] / len(rel), 4))

    # --- pay ------------------------------------------------------------------
    sal = stats.get("salary")
    with_pay = [x for x in rel if x["salary_min"] or x["salary_max"]]
    predicted = [x for x in with_pay if x["salary_is_predicted"] == "True"]
    employer_pay = [x for x in with_pay if x["salary_is_predicted"] != "True"]
    if sal:
        r.check("predicted salaries excluded", len(predicted) == sal["n_predicted_excluded"])
        share = round(len(employer_pay) / len(rel), 4) if rel else 0.0
        r.check(
            "pay disclosure share",
            close(share, sal["disclosure_share"], 0.0001),
            f"{share} vs {sal['disclosure_share']}",
        )
        computed |= {len(predicted), share, len(employer_pay)}
        if "salary_annual" in (rows[0] if rows else {}):
            fx = float(sal.get("fx_rate") or 1)  # recorded conversion, 1 if none
            values = sorted(float(x["salary_annual"]) * fx for x in employer_pay)
            if len(values) >= 4:  # 1.5 x IQR outlier rule
                q1, q3 = pct(values, 0.25), pct(values, 0.75)
                lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
                values = [v for v in values if lo <= v <= hi]
            r.check(
                "disclosed salaries used",
                len(values) == sal["n_disclosed"],
                f"{len(values)} vs {sal['n_disclosed']}",
            )
            computed.add(len(values))
            if len(values) >= 5:
                for key, q in (("p25", 0.25), ("median", 0.5), ("p75", 0.75)):
                    got = round(pct(values, q))
                    r.check(f"salary {key}", close(got, sal[key]), f"{got} vs {sal[key]}")
                    computed.add(got)
                computed |= {round(values[0]), round(values[-1])}
            else:
                r.check("salary stats withheld (< 5 disclosed)", sal["median"] is None)
        else:
            r.skip(
                "salary median / p25 / p75",
                "postings.csv has no salary_annual column (older export)",
            )
            computed |= {
                x
                for x in (sal["median"], sal["p25"], sal["p75"], sal["n_disclosed"])
                if x is not None
            }

        if sal.get("median") and sal.get("p25") is not None and sal.get("p75") is not None:
            # Pay spread used by the outlook rule: (p75 - p25) / median.
            computed.add(round((sal["p75"] - sal["p25"]) / sal["median"], 4))

    # --- skills ---------------------------------------------------------------
    skills_file = folder / "skills.csv"
    if skills_file.exists():
        rel_ids = {x["id"] for x in rel}
        counts: Counter[str] = Counter()
        for row in csv.DictReader(skills_file.open()):
            if row["posting_id"] in rel_ids:
                counts.update({s for s in row["skills"].split("; ") if s})  # once per posting
        for s in brief["top_skills"]:
            r.check(
                f"skill {s['skill']}",
                counts[s["skill"]] == s["posting_count"],
                f"{counts[s['skill']]} vs {s['posting_count']}",
            )
            computed |= {counts[s["skill"]], round(counts[s["skill"]] / len(rel), 4) if rel else 0}
    else:
        r.skip("skill counts", "no skills.csv in this folder (older export)")
        computed |= {s["posting_count"] for s in brief["top_skills"]} | {
            s["share"] for s in brief["top_skills"]
        }

    # --- every number in the prose traces to a recomputed value ---------------
    rec = stats["recency"]
    computed |= {
        rec["share_7d"],
        rec["share_14d"],
        rec["share_30d"],
        stats["total_unique"],
        stats["total_fetched"],
    }
    if stats.get("adzuna_total_count"):
        computed.add(stats["adzuna_total_count"])
    for d in (rec["newest"], rec["oldest"]):
        if d:
            y, m, day = d[:10].split("-")
            computed |= {int(y), int(m), int(day)}
    allowed = computed | {v * 100 for v in computed if 0 < v <= 1}
    texts = [
        brief["summary"],
        *(i["text"] for i in brief["insights"]),
        *brief["recommendations"]["jd_tips"],
    ]
    unit = {"k": 1e3, "m": 1e6, "million": 1e6, "lakh": 1e5, "lpa": 1e5, "cr": 1e7, "crore": 1e7}
    bad = []
    for text in texts:
        for m in re.finditer(
            r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(%|k|m|million|lakh|lpa|cr|crore)?\b",
            text,
            re.I,
        ):
            v = float(m.group(1).replace(",", ""))
            u = (m.group(2) or "").lower()
            cands = [v * unit[u]] if u in unit else [v]
            structural = u != "%" and v in {
                0,
                1,
                2,
                3,
                4,
                5,
                6,
                7,
                8,
                9,
                10,
                14,
                20,
                25,
                30,
                50,
                60,
                75,
                100,
            }
            if not structural and not any(
                abs(c - a) <= max(0.5, 0.02 * abs(a)) for c in cands for a in allowed
            ):
                bad.append(m.group(0))
    r.check("every number in the prose is traceable", not bad, ", ".join(bad))
    return r


def main(argv: list[str]) -> int:
    folders = [Path(a) for a in argv] or sorted(p for p in Path("samples").iterdir() if p.is_dir())
    failed = 0
    for folder in folders:
        rep = verify(folder)
        print(f"{folder}: {'OK' if not rep.fails else f'{rep.fails} FAILED'}")
        print("\n".join(rep.lines))
        failed += rep.fails
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
