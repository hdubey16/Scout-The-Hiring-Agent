"""Number-traceability validator for LLM-written text.

Role in the graph: ``write_brief`` runs this on the LLM's draft. Every number
in the prose must match (within rounding) a number we computed. This is a
check on text the LLM *wrote for humans*, not a way of parsing structured
output: the brief's structure already came back as a validated Pydantic
object.

Tolerance: a written number matches a known value if it is within 2% (or
0.5 absolute) of it, after applying any unit the text gives: "%" compares
against shares x100, "k" x1e3, "M/million" x1e6, "lakh/LPA/L" x1e5,
"crore/cr" x1e7. Small structural numbers (e.g. "last 14 days", "top 3")
are always allowed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from pydantic import BaseModel

# Numbers that describe the method, not the market (window sizes, "top N", quartiles).
STRUCTURAL = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14, 20, 25, 30, 50, 60, 75, 100}
UNIT_SCALE = {
    "k": 1e3, "thousand": 1e3,
    "m": 1e6, "mn": 1e6, "million": 1e6,
    "lakh": 1e5, "lakhs": 1e5, "lpa": 1e5, "l": 1e5,
    "cr": 1e7, "crore": 1e7, "crores": 1e7,
}  # fmt: skip
_NUM = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*(%|k\b|thousand\b|mn\b|m\b|million\b|lakhs?\b|lpa\b|l\b|crores?\b|cr\b)?",
    re.I,
)


def _walk(obj: Any) -> Iterable[float]:
    if isinstance(obj, BaseModel):
        obj = obj.model_dump()
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, int | float):
        yield float(obj)
    elif isinstance(obj, datetime):
        yield from (float(obj.year), float(obj.month), float(obj.day))
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list | tuple | set):
        for v in obj:
            yield from _walk(v)


def allowed_values(*sources: Any) -> set[float]:
    """Every number in the given models/dicts, plus shares expressed as percentages."""
    out: set[float] = set()
    for value in _walk(list(sources)):
        out.add(value)
        if 0 < abs(value) <= 1:
            out.add(round(value * 100, 4))
    return out


def find_numbers(text: str) -> list[tuple[str, float, str]]:
    """(raw match, numeric value, unit) for each number in the text."""
    found = []
    for m in _NUM.finditer(text or ""):
        value = float(m.group(1).replace(",", ""))
        found.append((m.group(0).strip(), value, (m.group(2) or "").lower()))
    return found


def _close(x: float, allowed: set[float]) -> bool:
    return any(abs(x - a) <= max(0.5, 0.02 * abs(a)) for a in allowed)


def unsupported_numbers(text: str, allowed: set[float]) -> list[str]:
    bad = []
    for raw, value, unit in find_numbers(text):
        if unit == "%":
            ok = value in (0, 100) or _close(value, allowed)
        elif unit in UNIT_SCALE:
            ok = _close(value * UNIT_SCALE[unit], allowed) or _close(value, allowed)
        else:
            ok = value in STRUCTURAL or _close(value, allowed)
        if not ok:
            bad.append(raw)
    return bad
