"""Test doubles: a scripted chat model and a fake Adzuna backend.

``ScriptedModel`` answers according to *which tool schema is bound*: when
``with_structured_output(IntakeResult)`` is used it calls the ``IntakeResult``
responder; when ``search_jobs`` is bound it calls the agent responder. This
lets one fake play every role in the graph while exercising the real
LangChain structured-output parsing path.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

Responder = Callable[[list[BaseMessage]], Any]


class ScriptedModel(BaseChatModel):
    responders: dict[str, Any] = Field(default_factory=dict)
    log: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools], **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        names = [t["function"]["name"] for t in kwargs.get("tools", [])]
        self.log.append(",".join(names) or "plain")
        msg = AIMessage(content="ok")
        if "search_jobs" in names:
            calls = self.responders.get("search_jobs", lambda m: [])(messages)
            msg = AIMessage(
                content="" if calls else "done",
                tool_calls=[
                    {"name": "search_jobs", "args": a, "id": f"call_{i}_{len(messages)}"}
                    for i, a in enumerate(calls)
                ],
            )
        elif names:
            name = names[0]
            fn = self.responders.get(name)
            if fn is None:
                raise RuntimeError(f"no responder for {name}")
            out = fn(messages)
            if isinstance(out, Exception):
                raise out
            msg = AIMessage(content="", tool_calls=[{"name": name, "args": out, "id": "s1"}])
        return ChatResult(generations=[ChatGeneration(message=msg)])


# --------------------------------------------------------------------------- helpers
def human_text(messages: list[BaseMessage]) -> str:
    return "\n".join(str(m.content) for m in messages if m.type == "human")


def data_json(messages: list[BaseMessage]) -> dict:
    text = human_text(messages)
    return json.loads(text.split("DATA (JSON):", 1)[1].split("\nThese numbers")[0].strip())


def batch_json(messages: list[BaseMessage]) -> dict:
    # Only the first human message is the batch; later ones are retry feedback.
    text = str(next(m.content for m in messages if m.type == "human"))
    return json.loads(text[text.index("{") : text.rindex("}") + 1])


SKILL_VOCAB = ["SQL", "Python", "Power BI", "Excel", "Tableau", "postgres", "AWS", "Java"]


def default_responders(
    *,
    role: str = "Data Analyst",
    location: str = "Bangalore",
    country: str = "in",
    variants: list[str] | None = None,
    intake: Responder | None = None,
    pages: int = 5,
    target: int = 150,
) -> dict[str, Any]:
    variants = variants or [role]

    def intake_default(m):
        return {
            "request": {
                "role": role,
                "location": location,
                "country_code": country,
                "location_scope": "city",
            },
            "is_clear": True,
            "assumptions": ["Seniority not stated; assumed any level."],
        }

    def plan(m):
        return {
            "title_variants": variants,
            "where": location,
            "country": country,
            "rationale": "test plan",
            "target_postings": target,
        }

    def agent(m):
        # Read the plan from the system prompt, as the real model would.
        sys_text = str(m[0].content)
        where = re.search(r"- location: (.*?) \(alternative", sys_text).group(1)
        where = None if where == "(whole country)" else where
        days = int(re.search(r"max_days_old: (\d+)", sys_text).group(1))
        plan_variants = ast.literal_eval(
            re.search(r"- title variants: (\[.*?\])", sys_text).group(1)
        )
        done = [x for x in m if isinstance(x, ToolMessage)]
        if not done:
            return [
                {"what": v, "where": where, "country": country, "page": 1, "max_days_old": days}
                for v in plan_variants
            ]
        # Behave like the prompt asks: next page only for the latest results that
        # said "more pages likely" and returned new postings.
        latest = []
        for x in reversed(m):
            if not isinstance(x, ToolMessage):
                break
            latest.append(x)
        nxt = []
        for x in latest:
            q = (x.artifact or {}).get("query", {})
            if "more pages likely" in str(x.content) and "new=0" not in str(x.content):
                nxt.append({**q, "page": q["page"] + 1})
        return nxt[: max(0, pages * 50)]

    def extract(m):
        b = batch_json(m)
        items = []
        for p in b["postings"]:
            text = f"{p['title']} {p.get('description', '')}".lower()
            skills = [s for s in SKILL_VOCAB if s.lower() in text]
            items.append({"posting_id": p["id"], "skills": skills, "is_relevant": True})
        return {"batch_index": b["batch_index"], "items": items}

    def brief(m):
        d = data_json(m)
        n = d["demand"]["relevant_count"]
        insights = [
            {
                "text": f"There are {n} relevant open postings.",
                "category": "demand",
                "confidence": "High",
                "postings_behind": n,
                "confidence_reason": "count",
            }
        ]
        for s in d["top_skills"][:2]:
            insights.append(
                {
                    "text": f"{s['skill']} appears in {s['posting_count']} postings.",
                    "category": "skills",
                    "confidence": "High",
                    "postings_behind": s["posting_count"],
                    "confidence_reason": "count",
                }
            )
        return {
            "summary": f"We analysed {n} relevant postings.",
            "insights": insights,
            "recommendations": {
                "job_title": role,
                "lead_skills": [s["skill"] for s in d["top_skills"][:3]],
                "jd_tips": ["State the salary range."],
            },
            "outlook_reason": "Based on the computed signals.",
        }

    return {
        "IntakeResult": intake or intake_default,
        "SearchPlan": plan,
        "search_jobs": agent,
        "TitleSynonyms": lambda m: {"titles": []},
        "BatchSkills": extract,
        "SkillMerges": lambda m: {"merges": []},
        "BriefDraft": brief,
    }


def install_model(responders: dict[str, Any], fallback: dict[str, Any] | None = None):
    """Install fakes into scout.llm; returns the primary model (for call logs)."""
    from scout import llm

    primary = ScriptedModel(responders=responders)
    fb = ScriptedModel(responders=fallback) if fallback else None
    llm.set_model_factory(lambda purpose, role: primary if role == "primary" else fb)
    return primary


# --------------------------------------------------------------------------- fake Adzuna
def make_raw(i: int, title: str = "Data Analyst", **kw) -> dict:
    now = datetime.now(UTC)
    raw = {
        "id": f"p{i:05d}",
        "title": title,
        "company": {"display_name": f"Company {i % 40}"},
        # Distinct display names so the fingerprint dedupe sees distinct ads.
        "location": {
            "display_name": f"Bangalore - site {i}",
            "area": ["India", "Karnataka", "Bangalore"],
        },
        "created": (now - timedelta(days=i % 30)).isoformat().replace("+00:00", "Z"),
        "description": f"Ref {i}. Must know SQL and Python; Power BI a plus. "
        + ("Excel " if i % 2 else ""),
        "salary_min": 800000 + (i % 10) * 50000,
        "salary_max": 1200000 + (i % 10) * 50000,
        "salary_is_predicted": "1" if i % 4 == 0 else "0",
        "redirect_url": f"https://example.test/{i}",
        "category": {"label": "IT Jobs"},
    }
    raw.update(kw)
    return raw


def install_adzuna(monkeypatch, per_query: int | Callable[[dict], int] = 60, fail: bool = False):
    """Replace adzuna.fetch_page with an in-memory generator. Returns the call log."""
    from scout.tools import adzuna

    calls: list[dict] = []

    def fake_fetch_page(**kw):
        calls.append(kw)
        if fail:
            raise adzuna.AdzunaError("HTTP 503 after 4 attempts (rate limit or server error)")
        total = per_query(kw) if callable(per_query) else per_query
        page = kw.get("page", 1)
        start = (page - 1) * 50
        seed = abs(hash((kw["what"], kw.get("where") or ""))) % 1000 * 1000
        title = re.sub(r"\s+", " ", kw["what"]).strip()
        results = [make_raw(seed + i, title=title) for i in range(start, min(total, start + 50))]
        return {"count": total, "results": results}

    monkeypatch.setattr(adzuna, "fetch_page", fake_fetch_page)
    return calls
