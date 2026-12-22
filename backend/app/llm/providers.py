"""LLM providers behind a small interface.

A provider turns a `PromptPayload` into raw JSON text. It never sees the database and
never decides what is shown: `app.services.anomalies` validates its output and falls
back to the rule-based engine on any `LLMError`. Error messages raised here are shown
to users as the reason for the fallback, so they never include prompt or log content.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings
from app.llm.prompt import LLM_OUTPUT_SCHEMA, PromptPayload

logger = logging.getLogger(__name__)

# Server-side refusal fallback: if the model declines (safety classifier), the API
# re-runs the request on a model it picks for that refusal category.
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(Exception):
    """Base class: any failure that should trigger the rule-based fallback."""


class LLMUnavailable(LLMError):
    """The provider could not be reached or rejected the request."""


class LLMRefused(LLMError):
    """The model declined to answer."""


class LLMInvalidOutput(LLMError):
    """The model answered, but the output is unusable (truncated, not JSON, failed checks)."""


@dataclass(frozen=True, slots=True)
class LLMResult:
    text: str
    model: str  # the model that actually produced the answer (may be a fallback model)


class LLMProvider(Protocol):
    name: str
    model: str

    def generate(self, payload: PromptPayload) -> LLMResult: ...


class AnthropicProvider:
    """Claude via the official Anthropic SDK, with structured JSON output."""

    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str,
        effort: str,
        timeout_seconds: float,
        refusal_fallback: bool = True,
        max_tokens: int = 16000,
    ) -> None:
        import anthropic  # imported lazily: the API runs without the SDK when LLM is off

        self._anthropic = anthropic
        # The SDK retries transient failures (429/5xx/timeouts) itself, max_retries times.
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=2)
        self.model = model
        self._effort = effort
        self._refusal_fallback = refusal_fallback
        self._max_tokens = max_tokens

    def generate(self, payload: PromptPayload) -> LLMResult:
        sdk = self._anthropic
        extra: dict[str, object] = {}
        if self._refusal_fallback:
            extra = {"betas": [REFUSAL_FALLBACK_BETA], "fallbacks": "default"}
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=self._max_tokens,
                system=payload.system,
                messages=[{"role": "user", "content": payload.user}],
                output_config={
                    "effort": self._effort,
                    "format": {"type": "json_schema", "schema": LLM_OUTPUT_SCHEMA},
                },
                **extra,  # type: ignore[arg-type]
            )
        except sdk.AuthenticationError as exc:
            raise LLMUnavailable("the API key was rejected") from exc
        except sdk.PermissionDeniedError as exc:
            raise LLMUnavailable("the API key is not allowed to use this model") from exc
        except sdk.NotFoundError as exc:
            raise LLMUnavailable(f"model '{self.model}' was not found") from exc
        except sdk.RateLimitError as exc:
            raise LLMUnavailable("the provider rate limit was reached") from exc
        except sdk.BadRequestError as exc:
            logger.warning("LLM request rejected (request id %s)", getattr(exc, "request_id", None))
            raise LLMUnavailable("the provider rejected the request") from exc
        except sdk.APIStatusError as exc:
            raise LLMUnavailable(f"the provider returned HTTP {exc.status_code}") from exc
        except sdk.APITimeoutError as exc:
            raise LLMUnavailable("the provider did not respond in time") from exc
        except sdk.APIConnectionError as exc:
            raise LLMUnavailable("the provider could not be reached") from exc

        if response.stop_reason == "refusal":
            category = getattr(response.stop_details, "category", None) if response.stop_details else None
            raise LLMRefused(f"the model declined to answer ({category or 'no category'})")
        if response.stop_reason == "max_tokens":
            raise LLMInvalidOutput("the answer was cut off at the token limit")
        text = next((block.text for block in response.content if block.type == "text"), None)
        if not text:
            raise LLMInvalidOutput("the answer contained no text")
        return LLMResult(text=text, model=response.model)


def build_provider(settings: Settings) -> LLMProvider | None:
    """Return the configured provider, or None when explanations should be rule-based only."""
    if not settings.llm_configured:
        return None
    assert settings.llm_api_key is not None  # guaranteed by llm_configured
    if settings.llm_provider == "anthropic":
        try:
            return AnthropicProvider(
                api_key=settings.llm_api_key.get_secret_value(),
                model=settings.llm_model,
                effort=settings.llm_effort,
                timeout_seconds=settings.llm_timeout_seconds,
                refusal_fallback=settings.llm_refusal_fallback,
            )
        except ImportError:
            logger.error("LLM_PROVIDER=anthropic but the 'anthropic' package is not installed; using rules only.")
            return None
    return None
