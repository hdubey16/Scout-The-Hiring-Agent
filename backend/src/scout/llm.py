"""LLM provider factory and the validated structured-output helper.

Role in the graph: every node that talks to a model goes through this module,
so nodes never import a provider SDK. That gives us one place to
(1) switch providers via env, (2) set temperature / reasoning effort per
purpose, (3) enforce "Pydantic-validated or nothing" structured output with
retries and a fallback model, and (4) swap in a fake model for tests.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, Literal, TypeVar, cast

from langchain_core.exceptions import ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel, ValidationError

from scout import config

Purpose = Literal["extract", "plan", "agent", "write"]

DEFAULT_PROVIDER = "gemini"
DEFAULT_MODEL = "gemini-3.5-flash"
T = TypeVar("T", bound=BaseModel)

# Test hook: a callable (purpose, role) -> model, role is "primary" or "fallback".
ModelFactory = Callable[[str, str], BaseChatModel | None]
_factory_override: ModelFactory | None = None


def set_model_factory(factory: ModelFactory | None) -> None:
    """Install (or clear, with None) a model factory. Used only by the test suite."""
    global _factory_override
    _factory_override = factory


class LLMConfigError(RuntimeError):
    """Raised at start-up when the configured provider cannot be built."""


def _build(provider: str, model: str, purpose: str) -> BaseChatModel:
    temperature = config.TEMPERATURE.get(purpose, 0.1)
    effort = config.REASONING_EFFORT.get(purpose)
    provider = provider.lower().strip()

    if provider == "sarvam":
        key = os.getenv("SARVAM_API_KEY", "").strip()
        if not key or key.startswith("your-"):  # empty or the .env.example placeholder
            raise LLMConfigError("SARVAM_API_KEY is not set. Add it to .env (see .env.example).")
        if os.getenv("SARVAM_CLIENT", "sarvam_native") == "sarvam_openai":
            # Documented fallback path: Sarvam's OpenAI-compatible endpoint.
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=model,
                api_key=key,
                base_url="https://api.sarvam.ai/v1",
                temperature=temperature,
                timeout=120,
            )
        from langchain_sarvam import ChatSarvam

        kwargs: dict = {"model": model, "temperature": temperature, "sarvam_api_key": key}
        if effort:
            kwargs["reasoning_effort"] = effort
        return ChatSarvam(**kwargs)

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        if not os.getenv("OPENAI_API_KEY"):
            raise LLMConfigError("OPENAI_API_KEY is not set.")
        return ChatOpenAI(model=model, temperature=temperature, timeout=120)

    if provider == "anthropic":
        try:
            from langchain_anthropic import ChatAnthropic
        except ImportError as exc:  # optional dependency
            raise LLMConfigError("pip install langchain-anthropic to use Anthropic.") from exc
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise LLMConfigError("ANTHROPIC_API_KEY is not set.")
        return ChatAnthropic(model=model, temperature=temperature, timeout=120)

    if provider == "gemini":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:  # optional dependency
            raise LLMConfigError("pip install langchain-google-genai to use Gemini.") from exc
        key = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
        if not key or key.startswith("your-"):  # empty or the .env.example placeholder
            raise LLMConfigError(
                "GOOGLE_API_KEY is not set. Create a key at https://aistudio.google.com/apikey "
                "and add it to .env."
            )
        return ChatGoogleGenerativeAI(
            model=model, temperature=temperature, api_key=key, timeout=120, max_retries=2
        )

    raise LLMConfigError(f"Unknown LLM_PROVIDER '{provider}'.")


def get_model(purpose: Purpose) -> BaseChatModel:
    """Primary chat model for a purpose."""
    if _factory_override is not None:
        model = _factory_override(purpose, "primary")
        assert model is not None
        return model
    return _build(
        os.getenv("LLM_PROVIDER", DEFAULT_PROVIDER), os.getenv("LLM_MODEL", DEFAULT_MODEL), purpose
    )


def get_fallback_model(purpose: Purpose) -> BaseChatModel | None:
    """Optional fallback model; None when not configured."""
    if _factory_override is not None:
        return _factory_override(purpose, "fallback")
    provider = os.getenv("LLM_FALLBACK_PROVIDER", "").strip()
    model = os.getenv("LLM_FALLBACK_MODEL", "").strip()
    if not provider or not model:
        return None
    try:
        return _build(provider, model, purpose)
    except LLMConfigError:
        return None


def model_label() -> str:
    """Human-readable model name for run notes."""
    if _factory_override is not None:
        return "test-model (injected by the test suite)"
    label = f"{os.getenv('LLM_PROVIDER', DEFAULT_PROVIDER)}:{os.getenv('LLM_MODEL', DEFAULT_MODEL)}"
    fb = os.getenv("LLM_FALLBACK_MODEL", "").strip()
    return f"{label} (fallback {os.getenv('LLM_FALLBACK_PROVIDER')}:{fb})" if fb else label


def check_llm_config() -> None:
    """Fail fast with a readable message (not a stack trace) on bad config."""
    get_model("plan")


@dataclass
class StructuredResult(Generic[T]):  # noqa: UP046 - explicit Generic reads clearer
    """Outcome of a structured call: a validated value or None plus error notes."""

    value: T | None
    errors: list[str] = field(default_factory=list)


def _attempt(model: BaseChatModel, schema: type[T], messages: list[BaseMessage]) -> T:
    """One structured call. Raises ValueError with a readable reason on failure."""
    runnable = model.with_structured_output(schema, method="function_calling", include_raw=True)
    # include_raw=True always returns {'raw', 'parsed', 'parsing_error'} (typed as a union).
    out = cast(dict[str, Any], runnable.invoke(messages))
    if out.get("parsing_error") is not None:
        raise ValueError(str(out["parsing_error"]))
    parsed = out.get("parsed")
    if parsed is None:
        raise ValueError(f"Model did not return a {schema.__name__} tool call.")
    # Re-validate explicitly: some providers hand back dicts.
    return parsed if isinstance(parsed, schema) else schema.model_validate(parsed)


def _first_line(text: str, limit: int = 160) -> str:
    """Errors land in a client-facing brief: keep one short line, not a provider dump."""
    line = text.strip().splitlines()[0] if text.strip() else "no detail"
    return line if len(line) <= limit else line[: limit - 1] + "…"


def structured_call(
    schema: type[T],
    messages: Sequence[BaseMessage],
    purpose: Purpose,
    *,
    retries: int = config.STRUCTURED_RETRIES,
) -> StructuredResult[T]:
    """Call the model for a Pydantic object, never crashing.

    Order: primary model (1 + ``retries`` attempts, each retry appends the
    validation error so the model can fix it) -> fallback model (same loop)
    -> give up and return ``value=None`` with every error recorded. The
    calling node decides how to degrade.
    """
    errors: list[str] = []
    for role in ("primary", "fallback"):
        next_step = "trying the fallback model" if role == "primary" else "no model left"
        try:
            model = get_model(purpose) if role == "primary" else get_fallback_model(purpose)
        except LLMConfigError as exc:
            errors.append(f"{role} model unavailable: {exc}")
            continue
        if model is None:
            continue
        convo = list(messages)
        for attempt in range(retries + 1):
            try:
                return StructuredResult(_attempt(model, schema, convo), errors)
            except (ValidationError, ValueError) as exc:
                reason = str(exc)[:800]  # full reason goes back to the model, not the brief
                errors.append(
                    f"{schema.__name__} {role} attempt {attempt + 1}: invalid output, "
                    f"asked the model to correct it ({_first_line(reason)})"
                )
                convo = [
                    *convo,
                    HumanMessage(
                        f"Your previous answer failed validation: {reason}\n"
                        f"Call the {schema.__name__} tool again with corrected arguments."
                    ),
                ]
            except ModelRateLimitError:
                # Quota / rate limit: retrying the same model at once only burns time
                # and quota (the client already retried transient 429s). Move on.
                errors.append(
                    f"{schema.__name__} {role}: provider quota or rate limit reached "
                    f"(HTTP 429); {next_step}."
                )
                break
            except Exception as exc:  # network / provider errors
                errors.append(
                    f"{schema.__name__} {role} attempt {attempt + 1}: "
                    f"{type(exc).__name__} ({_first_line(str(exc))})"
                )
    return StructuredResult(None, errors)
