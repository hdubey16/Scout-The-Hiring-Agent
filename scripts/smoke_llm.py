"""Smoke test for the configured LLM: plain prompt, tool call, structured output.

Run: python scripts/smoke_llm.py
Exit code 0 only if all three checks pass.
"""

from __future__ import annotations

import sys

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from scout.llm import LLMConfigError, get_model, model_label, structured_call


@tool
def get_weather(city: str) -> str:
    """Return the weather for a city."""
    return f"Sunny in {city}"


class CityFact(BaseModel):
    city: str = Field(description="City name")
    country_code: str = Field(description="ISO alpha-2 country code, lower case")


def main() -> int:
    print(f"Model: {model_label()}")
    try:
        model = get_model("plan")
    except LLMConfigError as exc:
        print(f"CONFIG ERROR: {exc}")
        return 2
    ok = True

    try:
        reply = model.invoke([HumanMessage("Reply with the single word: pong")])
        print(f"(a) plain prompt     PASS  -> {str(reply.content)[:60]!r}")
    except Exception as exc:
        ok = False
        print(f"(a) plain prompt     FAIL  -> {exc!r}")

    try:
        msg = model.bind_tools([get_weather]).invoke(
            [HumanMessage("What's the weather in Pune? Use the tool.")]
        )
        calls = getattr(msg, "tool_calls", [])
        passed = bool(calls) and calls[0]["name"] == "get_weather"
        ok &= passed
        print(f"(b) bind_tools       {'PASS' if passed else 'FAIL'}  -> {calls}")
    except Exception as exc:
        ok = False
        print(f"(b) bind_tools       FAIL  -> {exc!r}")

    result = structured_call(
        CityFact, [HumanMessage("Give the city and country code for Bengaluru.")], "plan"
    )
    passed = result.value is not None
    ok &= passed
    print(f"(c) structured out   {'PASS' if passed else 'FAIL'}  -> {result.value}")
    for err in result.errors:
        print(f"    note: {err}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
