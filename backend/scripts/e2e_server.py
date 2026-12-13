"""Demo / end-to-end server: the real API + built frontend, with a fake LLM and fake Adzuna.

Run: python backend/scripts/e2e_server.py --port 8765
Used by the Playwright tests (frontend/playwright.config.ts) and for UI demos
without API keys. It spends no API calls. A short delay per model call makes
the live graph animation visible. Never used in production.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND / "src"), str(BACKEND)]

STATE = Path(tempfile.mkdtemp(prefix="scout-e2e-"))
os.environ.update(
    SCOUT_STATE_DIR=str(STATE / "state"),
    SCOUT_OUTPUT_DIR=str(STATE / "outputs"),
    ADZUNA_APP_ID="e2e-id",
    ADZUNA_APP_KEY="e2e-key",
    ADZUNA_CACHE="0",
    ADZUNA_MIN_INTERVAL="0",
)


class _Patch:
    """Minimal stand-in for pytest's monkeypatch used by tests.fakes helpers."""

    setattr = staticmethod(setattr)


def install_fakes(delay: float) -> None:
    from tests.fakes import default_responders, install_adzuna, install_model
    from tests.test_graph import ambiguous_intake

    def texas_or_default(m):
        text = "\n".join(str(x.content) for x in m)
        if "Engineer, Texas" in text:
            return ambiguous_intake(m)
        if "Nowhere Role" in text:
            return {"request": {"role": "Nowhere Role", "location": "Pune", "country_code": "in",
                                "location_scope": "city"}, "is_clear": True}  # fmt: skip
        return default_responders()["IntakeResult"](m)

    responders = default_responders(intake=texas_or_default)

    def plan_from_request(m):
        # Plan from the parsed request, as the real planner does.
        text = "\n".join(str(x.content) for x in m if x.type == "human")
        req = json.loads(text.split("Request: ", 1)[1].split("\nAdzuna country code:")[0])
        return {
            "title_variants": [req["role"]],
            "where": req["location"],
            "country": req.get("country_code") or "in",
            "rationale": f"Search for {req['role']} postings in {req['location']}.",
        }

    responders["SearchPlan"] = plan_from_request

    def slow(fn):
        def wrapped(m):
            time.sleep(delay)
            return fn(m)

        return wrapped

    install_model({k: slow(v) for k, v in responders.items()})

    def per_query(kw):
        return 0 if "Nowhere" in kw["what"] else 120

    install_adzuna(_Patch(), per_query=per_query)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--delay", type=float, default=0.25)
    args = p.parse_args()
    install_fakes(args.delay)

    import uvicorn
    from api.main import app

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
