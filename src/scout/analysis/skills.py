"""Skill canonicalisation and counting (pure Python, unit-tested).

Role in the graph: ``merge_skills`` uses this after all extraction batches
finish. Three layers:
  1. a hand-written alias map (data/skill_aliases.json) for well-known variants;
  2. LLM-proposed merges for the remaining strings, accepted only when every
     string involved is already in the list (``accept_merges``);
  3. counting *unique postings* per canonical skill.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from scout import config
from scout.schemas import SkillCount, SkillMerges

# Words the model sometimes returns that describe a job, not a skill. Dropped
# deterministically (found in real runs: "data", "Engineering", "software").
GENERIC_TERMS = {
    "data", "software", "engineering", "engineer", "design", "services", "service",
    "systems", "system", "technology", "technologies", "solutions", "development",
    "business", "it", "tools", "tool", "platform", "platforms", "product", "products",
    "application", "applications", "experience", "work", "team", "teams", "office",
    "environment", "analysis", "analytics", "operations", "support", "management",
    "projects", "project", "customers", "clients", "quality", "innovation", "ai-driven",
}  # fmt: skip

_EDGE_PUNCT = re.compile(r"^[^\w+#.]+|[^\w+#]+$")


def norm_skill(raw: str) -> str:
    """Lower-case, collapse whitespace, trim edge punctuation (keeps C++, C#, .NET)."""
    s = " ".join((raw or "").lower().split())
    return _EDGE_PUNCT.sub("", s)


@lru_cache(maxsize=4)
def load_aliases(path: Path = config.SKILL_ALIAS_PATH) -> dict[str, str]:
    """Map normalised variant -> canonical display name."""
    data: dict[str, list[str]] = json.loads(Path(path).read_text())
    out: dict[str, str] = {}
    for canonical, variants in data.items():
        out[norm_skill(canonical)] = canonical
        for v in variants:
            out[norm_skill(v)] = canonical
    return out


def accept_merges(merges: SkillMerges, allowed: Iterable[str]) -> tuple[dict[str, str], list[str]]:
    """Validate LLM merges: canonical and variants must all be strings we sent.

    Returns (variant_norm -> canonical display, rejection notes).
    """
    by_norm = {norm_skill(s): s for s in allowed}
    mapping: dict[str, str] = {}
    rejected: list[str] = []
    for m in merges.merges:
        canon_key = norm_skill(m.canonical)
        if canon_key not in by_norm:
            rejected.append(f"merge rejected: canonical '{m.canonical}' not in list")
            continue
        for v in m.variants:
            key = norm_skill(v)
            if key not in by_norm:
                rejected.append(f"merge rejected: variant '{v}' not in list")
            elif key != canon_key and key not in mapping:
                mapping[key] = by_norm[canon_key]
    return mapping, rejected


def canonicalise(
    per_posting: dict[str, list[str]], llm_map: dict[str, str] | None = None
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Map raw skills to canonical names.

    Returns (posting_id -> canonical skills, canonical -> raw variants merged).
    Display name for an un-aliased skill is its most common original spelling.
    """
    aliases = load_aliases()
    llm_map = llm_map or {}
    spellings: dict[str, Counter[str]] = defaultdict(Counter)
    for skills in per_posting.values():
        for raw in skills:
            if raw and raw.strip():
                spellings[norm_skill(raw)][raw.strip()] += 1

    def display(key: str) -> str:
        # Resolve LLM merges to a *key* first, so every route to the same skill
        # gets one display name (fixes "business intelligence" vs "Business Intelligence").
        if key in llm_map:
            key = norm_skill(llm_map[key])
        if key in aliases:
            return aliases[key]
        return spellings[key].most_common(1)[0][0] if spellings[key] else key

    out: dict[str, set[str]] = {}
    variants: dict[str, set[str]] = defaultdict(set)
    for pid, skills in per_posting.items():
        canon = set()
        for raw in skills:
            key = norm_skill(raw)
            if not key or key in GENERIC_TERMS:
                continue
            name = display(key)
            canon.add(name)
            variants[name].add(raw.strip())
        out[pid] = canon
    return out, variants


def unaliased(per_posting: dict[str, list[str]], limit: int) -> list[str]:
    """Most frequent distinct skills not covered by the alias map (sent to the LLM)."""
    aliases = load_aliases()
    counts: Counter[str] = Counter()
    first_spelling: dict[str, str] = {}
    for skills in per_posting.values():
        for raw in set(skills):
            key = norm_skill(raw)
            if key and key not in aliases and key not in GENERIC_TERMS:
                counts[key] += 1
                first_spelling.setdefault(key, raw.strip())
    return [first_spelling[k] for k, _ in counts.most_common(limit)]


def count_skills(
    canon_per_posting: dict[str, set[str]],
    variants: dict[str, set[str]],
    relevant_ids: set[str],
    denominator: int,
    top: int = config.TOP_SKILLS_STORED,
) -> list[SkillCount]:
    """Unique relevant postings per canonical skill, sorted by count then name."""
    counts: Counter[str] = Counter()
    for pid, skills in canon_per_posting.items():
        if pid in relevant_ids:
            counts.update(skills)  # a set: each skill once per posting
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:top]
    return [
        SkillCount(
            skill=name,
            posting_count=n,
            share=round(n / denominator, 4) if denominator else 0.0,
            variants_merged=sorted(v for v in variants.get(name, set()) if v != name),
        )
        for name, n in ranked
    ]
