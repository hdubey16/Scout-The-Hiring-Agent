"""Deterministic relevance filter for fetched postings.

Role in the graph: ``collect_postings`` uses this to decide which postings
count as evidence. It is rule-based (not LLM) so the "enough postings?"
routing decision is reproducible; the LLM later gets a second, softer look
during skill extraction (``is_relevant``).
"""

from __future__ import annotations

import re

from scout.schemas import Posting, SearchPlan, Seniority

_WORD = re.compile(r"[a-z0-9+#]+")
# Words that describe level, not role; ignored when matching titles.
LEVEL_WORDS = {
    "senior", "sr", "junior", "jr", "lead", "principal", "staff", "head", "intern",
    "internship", "trainee", "graduate", "entry", "level", "associate", "i", "ii", "iii",
    "mid", "chief", "the", "of", "and", "a", "an", "for", "in", "remote", "hybrid",
}  # fmt: skip
SENIOR_MARKERS = {"senior", "sr", "lead", "principal", "staff", "head", "director", "chief"}
JUNIOR_MARKERS = {"intern", "internship", "junior", "jr", "graduate", "trainee", "entry"}


def tokens(text: str) -> set[str]:
    """Lower-case word tokens with a naive plural strip ('analysts' -> 'analyst')."""
    out = set()
    for w in _WORD.findall((text or "").lower()):
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def key_tokens(variant: str) -> set[str]:
    return tokens(variant) - LEVEL_WORDS


def is_relevant(
    posting: Posting, plan: SearchPlan, seniority: Seniority = "any"
) -> tuple[bool, str]:
    """Return (relevant, reason). Rules, in order:

    1. Any exclude keyword in the title -> irrelevant.
    2. Seniority clearly contradicts the request (e.g. 'Senior' for an intern
       search) -> irrelevant.
    3. Title contains every key token of at least one title variant, or any
       include keyword -> relevant.
    """
    title_toks = tokens(posting.title)
    title_low = posting.title.lower()
    for kw in plan.exclude_keywords:
        if kw and kw.lower() in title_low:
            return False, f"title contains excluded keyword '{kw}'"
    if seniority in {"intern", "junior"} and title_toks & SENIOR_MARKERS:
        return False, "senior title for a junior/intern search"
    if seniority in {"senior", "lead"} and title_toks & JUNIOR_MARKERS:
        return False, "junior title for a senior search"
    for variant in plan.title_variants:
        keys = key_tokens(variant)
        if keys and keys <= title_toks:
            return True, f"title matches variant '{variant}'"
    for kw in plan.include_keywords:
        if kw and tokens(kw) and tokens(kw) <= title_toks:
            return True, f"title contains include keyword '{kw}'"
    return False, "title matches no variant or include keyword"
