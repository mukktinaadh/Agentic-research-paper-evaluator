"""
Abstract LLM provider interface with token budgeting for production use.
All providers enforce a conservative per-call budget (default 16k tokens input).
"""

from __future__ import annotations

import abc
import asyncio
import json
import logging
import random
import re
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx

from ..core.config import get_settings
from ..core.errors import LLMRequestError
from ..core.logging_utils import get_logger, log_event

# Conservative chars-per-token for English technical text (avoids exceeding 16k tokens).
DEFAULT_CHARS_PER_TOKEN_ESTIMATE = 3.5
DEFAULT_MAX_INPUT_TOKENS = 16000


@dataclass
class LLMResponse:
    """Normalized response from any provider."""

    text: str
    model: str
    usage: dict[str, Any] = field(default_factory=dict)
    raw: Any | None = None


class BaseLLMProvider(abc.ABC):
    """Async LLM abstraction; implementations must respect max_input_tokens."""

    def __init__(
        self,
        *,
        model: str | None = None,
        max_input_tokens: int = DEFAULT_MAX_INPUT_TOKENS,
        chars_per_token: float = DEFAULT_CHARS_PER_TOKEN_ESTIMATE,
    ) -> None:
        self.model = model
        self.max_input_tokens = max_input_tokens
        self.chars_per_token = chars_per_token
        self._logger = get_logger(f"{__name__}.{type(self).__name__}")

    @property
    def max_input_chars(self) -> int:
        """Hard cap on combined prompt size (system + user) in characters."""
        return int(self.max_input_tokens * self.chars_per_token)

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Single completion call with retries; messages must fit within max_input_chars."""
        self.validate_messages_size(messages)
        retry_settings = get_settings().retries
        total_chars = sum(len(m.get("content", "")) for m in messages)
        last_exc: Exception | None = None

        for attempt in range(1, retry_settings.max_attempts + 1):
            try:
                log_event(
                    self._logger,
                    logging.INFO,
                    "llm_request_start",
                    provider=type(self).__name__,
                    model=self.model,
                    attempt=attempt,
                    json_mode=json_mode,
                    estimated_prompt_tokens=self.estimate_tokens("x" * total_chars),
                    max_output_tokens=max_output_tokens,
                )
                response = await self._complete_once(
                    messages,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    json_mode=json_mode,
                )
                log_event(
                    self._logger,
                    logging.INFO,
                    "llm_request_success",
                    provider=type(self).__name__,
                    model=response.model,
                    attempt=attempt,
                    usage=response.usage,
                )
                return response
            except Exception as exc:
                last_exc = exc
                retryable = self._is_retryable_exception(exc)
                log_event(
                    self._logger,
                    logging.WARNING if retryable else logging.ERROR,
                    "llm_request_failure",
                    provider=type(self).__name__,
                    model=self.model,
                    attempt=attempt,
                    retryable=retryable,
                    error=str(exc),
                )
                if not retryable or attempt >= retry_settings.max_attempts:
                    break
                await asyncio.sleep(self._retry_delay_seconds(attempt))

        raise LLMRequestError(f"{type(self).__name__} request failed after retries: {last_exc}") from last_exc

    @abc.abstractmethod
    async def _complete_once(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Provider-specific completion implementation for a single attempt."""

    async def complete_stream(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Optional streaming; default raises NotImplementedError."""
        raise NotImplementedError("Streaming not implemented for this provider")

    def estimate_tokens(self, text: str) -> int:
        return max(1, int(len(text) / self.chars_per_token))

    def validate_messages_size(self, messages: list[dict[str, str]]) -> None:
        total = sum(len(m.get("content", "")) for m in messages)
        if total > self.max_input_chars:
            raise ValueError(
                f"Messages exceed budget: ~{self.estimate_tokens('x' * total)} tokens "
                f"({total} chars) > {self.max_input_tokens} token limit"
            )

    def _retry_delay_seconds(self, attempt: int) -> float:
        retry_settings = get_settings().retries
        base = retry_settings.base_delay_seconds
        delay = min(retry_settings.max_delay_seconds, base * (2 ** (attempt - 1)))
        jitter = random.uniform(0.0, min(0.5, delay * 0.25))
        return delay + jitter

    def _is_retryable_exception(self, exc: Exception) -> bool:
        if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError)):
            return True
        if isinstance(exc, httpx.HTTPStatusError):
            code = exc.response.status_code
            return code == 429 or 500 <= code < 600
        return False


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse first JSON object from model output (handles markdown fences)."""
    cleaned = text.strip()
    fence = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    # Try direct parse
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    # Find outermost braces
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise ValueError(f"No valid JSON object in model output: {text[:500]}...")


__all__ = [
    "BaseLLMProvider",
    "LLMResponse",
    "DEFAULT_MAX_INPUT_TOKENS",
    "DEFAULT_CHARS_PER_TOKEN_ESTIMATE",
    "extract_json_object",
]
