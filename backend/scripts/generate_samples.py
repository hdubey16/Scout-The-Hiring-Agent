"""Generate the two submission samples with the real Sarvam + Adzuna APIs.

Run: python scripts/generate_samples.py
Writes samples/<name>/{brief.json, brief.md, postings.csv, questions.json, run_log.txt}
and cross-checks the brief's numbers against postings.csv.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import shutil
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from scout.cli import preflight, run

SAMPLES = [
    ("clear_data_analyst_bangalore", "Data Analyst, Bangalore", []),
    ("ambiguous_engineer_texas", "Engineer, Texas", ["Software engineer", "Whole state"]),
]


class Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)


def verify(folder: Path) -> list[str]:
    """Re-derive key numbers from postings.csv; return a list of mismatches."""
    brief = json.loads((folder / "brief.json").read_text())
    rows = [r for r in csv.DictReader((folder / "postings.csv").open()) if r["relevant"] == "True"]
    s = brief["stats"]
    problems = []
    if len(rows) != s["relevant_count"]:
        problems.append(f"relevant_count {s['relevant_count']} != csv {len(rows)}")
    counts = Counter(r["company"] for r in rows if r["company"] != "Unknown")
    for e in s["top_employers"]:
        if counts[e["name"]] != e["count"]:
            problems.append(f"employer {e['name']}: {e['count']} != csv {counts[e['name']]}")
    sal = s.get("salary")
    if sal:
        with_pay = [r for r in rows if r["salary_min"] or r["salary_max"]]
        predicted = sum(r["salary_is_predicted"] == "True" for r in with_pay)
        if predicted != sal["n_predicted_excluded"]:
            problems.append(f"predicted {sal['n_predicted_excluded']} != csv {predicted}")
        employer = len(with_pay) - predicted
        if rows and round(employer / len(rows), 4) != sal["disclosure_share"]:
            problems.append(f"disclosure {sal['disclosure_share']} != csv {employer}/{len(rows)}")
    return problems


def main() -> int:
    if err := preflight():
        print(f"Configuration error: {err}")
        return 2
    root = Path(__file__).resolve().parents[2] / "samples"
    ok = True
    for name, request, answers in SAMPLES:
        print(f"\n=== {name}: {request!r} ===")
        log = io.StringIO()
        with contextlib.redirect_stdout(Tee(sys.stdout, log)):
            thread = f"sample-{name}-{datetime.now(UTC):%Y%m%d%H%M%S}"
            state, transcript = run(request, thread_id=thread, answers=answers)
        dest = root / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(state["output_dir"], dest)
        (dest / "questions.json").write_text(json.dumps(transcript, indent=2))
        (dest / "run_log.txt").write_text(log.getvalue())
        problems = verify(dest)
        paused = bool(transcript)
        print(f"paused for clarification: {paused}; csv cross-check: {problems or 'OK'}")
        ok &= not problems
    print(f"\nSamples written to {root}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
