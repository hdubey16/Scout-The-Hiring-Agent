"""Central configuration: every tunable threshold lives here.

Why one module: the interview question "where does the outlook rule come from?"
should have a one-file answer. Nodes import constants from here instead of
hard-coding numbers, and the README documents each one.

Environment variables are read once at import via ``python-dotenv``; the
Streamlit app copies ``st.secrets`` into ``os.environ`` before importing us.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = Path(os.getenv("SCOUT_OUTPUT_DIR") or PROJECT_ROOT / "outputs")
STATE_DIR = Path(os.getenv("SCOUT_STATE_DIR") or PROJECT_ROOT / ".scout")
CACHE_DIR = Path(os.getenv("ADZUNA_CACHE_DIR") or PROJECT_ROOT / ".cache" / "adzuna")
SKILL_ALIAS_PATH = DATA_DIR / "skill_aliases.json"


def env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    return int(raw) if raw else default


def env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    return float(raw) if raw else default


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


# --- LLM ---------------------------------------------------------------------
# Temperatures per purpose: deterministic for extraction/planning, a little
# freedom only for the prose of the brief.
TEMPERATURE = {"extract": 0.0, "plan": 0.1, "agent": 0.1, "write": 0.3}
# Reasoning effort per purpose (only used by providers that support it).
# Low for bulk extraction (speed/cost); provider default (None) for writing.
REASONING_EFFORT = {"extract": "low", "plan": "low", "agent": "low", "write": None}
STRUCTURED_RETRIES = 2  # extra attempts after the first, with the error fed back

# --- Clarification -----------------------------------------------------------
MAX_CLARIFY_ROUNDS = 2
MAX_QUESTIONS = 3

# --- Fetching ----------------------------------------------------------------
ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
ADZUNA_TIMEOUT_S = 15.0
ADZUNA_MAX_ATTEMPTS = 4
ADZUNA_CACHE_TTL_S = 24 * 3600
RESULTS_PER_PAGE = 50
MAX_TOOL_CALLS_PER_ROUND = env_int("MAX_TOOL_CALLS_PER_ROUND", 12)
MAX_PAGES_PER_VARIANT = env_int("MAX_PAGES_PER_VARIANT", 5)
MIN_RELEVANT = env_int("MIN_RELEVANT", 30)
MAX_FETCH_ATTEMPTS = 3  # 1 initial + 2 broadenings
BROADENED_MAX_DAYS_OLD = 60
BROADENED_DISTANCE_KM = 50

SUPPORTED_COUNTRIES = {
    "gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es",
    "fr", "in", "it", "mx", "nl", "nz", "pl", "sg", "za",
}  # fmt: skip

COUNTRY_CURRENCY = {
    "gb": "GBP", "us": "USD", "at": "EUR", "au": "AUD", "be": "EUR",
    "br": "BRL", "ca": "CAD", "ch": "CHF", "de": "EUR", "es": "EUR",
    "fr": "EUR", "in": "INR", "it": "EUR", "mx": "MXN", "nl": "EUR",
    "nz": "NZD", "pl": "PLN", "sg": "SGD", "za": "ZAR",
}  # fmt: skip

# Currency conversion: approximate reference rates (units of currency per 1 USD).
# Deliberately static and dated, not a live feed: the brief states the rate and date it
# used. Override with FX_RATES="INR=84.5,EUR=0.91" (units per USD) to refresh them.
FX_AS_OF = os.getenv("FX_AS_OF", "mid-2025 reference rates")
FX_UNITS_PER_USD: dict[str, float] = {
    "USD": 1.0, "EUR": 0.92, "GBP": 0.79, "INR": 85.0, "AUD": 1.52, "CAD": 1.37,
    "CHF": 0.88, "BRL": 5.5, "MXN": 18.5, "NZD": 1.68, "PLN": 3.95, "SGD": 1.34,
    "ZAR": 18.2,
}  # fmt: skip
for _pair in filter(None, os.getenv("FX_RATES", "").split(",")):
    _code, _, _rate = _pair.partition("=")
    if _code.strip() and _rate.strip():
        FX_UNITS_PER_USD[_code.strip().upper()] = float(_rate)

# --- Analysis ----------------------------------------------------------------
BATCH_SIZE = env_int("BATCH_SIZE", 50)
TOP_SKILLS_STORED = 20
MAX_SKILLS_FOR_LLM_CANON = 150

# Salary: annualisation multipliers and per-currency plausibility bands.
# A band maps an un-annotated number to its most plausible pay period:
# value < hourly_max -> hourly; < daily_max -> daily; < monthly_max -> monthly;
# else annual. Bands are deliberately conservative; text cues win over bands.
ANNUAL_MULTIPLIER = {"hourly": 2080, "daily": 260, "monthly": 12, "annual": 1}
PERIOD_BANDS: dict[str, dict[str, float]] = {
    "USD": {"hourly_max": 300, "daily_max": 2_000, "monthly_max": 20_000},
    "GBP": {"hourly_max": 250, "daily_max": 1_500, "monthly_max": 15_000},
    "EUR": {"hourly_max": 250, "daily_max": 1_500, "monthly_max": 15_000},
    "CAD": {"hourly_max": 300, "daily_max": 2_000, "monthly_max": 20_000},
    "AUD": {"hourly_max": 300, "daily_max": 2_000, "monthly_max": 20_000},
    "NZD": {"hourly_max": 300, "daily_max": 2_000, "monthly_max": 20_000},
    "SGD": {"hourly_max": 300, "daily_max": 2_000, "monthly_max": 25_000},
    "CHF": {"hourly_max": 300, "daily_max": 2_000, "monthly_max": 25_000},
    "INR": {"hourly_max": 0, "daily_max": 5_000, "monthly_max": 500_000},
    "ZAR": {"hourly_max": 1_000, "daily_max": 5_000, "monthly_max": 150_000},
    "BRL": {"hourly_max": 500, "daily_max": 2_000, "monthly_max": 60_000},
    "MXN": {"hourly_max": 1_000, "daily_max": 5_000, "monthly_max": 200_000},
    "PLN": {"hourly_max": 500, "daily_max": 3_000, "monthly_max": 60_000},
}
MIN_DISCLOSED_FOR_STATS = 5
OUTLIER_IQR_K = 1.5

# Confidence thresholds (see README "How confidence works").
CONF_HIGH_MIN_POSTINGS = 50
CONF_MEDIUM_MIN_POSTINGS = 15
CONF_HIGH_MIN_DISCLOSED = 30
CONF_HIGH_MAX_PAY_SPREAD = 0.6  # (p75 - p25) / median

# Hiring outlook rule thresholds.
OUTLOOK_DEMAND_HIGH_MIN_POSTINGS = 80
OUTLOOK_DEMAND_HIGH_MIN_RECENT14 = 0.4
OUTLOOK_COMPETITION_MIN_EMPLOYERS = 25
OUTLOOK_COMPETITION_MAX_TOP_SHARE = 0.15
OUTLOOK_PAY_PRESSURE_MIN_SPREAD = 0.6
OUTLOOK_SPECIALISED_TOP3_SHARE = 0.5

# --- Optional features -------------------------------------------------------
PLAN_APPROVAL = env_bool("PLAN_APPROVAL", False)
