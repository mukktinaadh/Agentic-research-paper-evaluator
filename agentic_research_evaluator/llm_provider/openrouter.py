"""OpenRouter provider (OpenAI-compatible HTTP API)."""

from __future__ import annotations

import json
import os
from typing import Any, AsyncIterator

import httpx

from ..core.errors import ProviderConfigurationError
from .base import BaseLLMProvider, LLMResponse


class OpenRouterProvider(BaseLLMProvider):
    """
    Env:
      OPENROUTER_API_KEY
      OPENROUTER_MODEL (optional, default meta-llama/llama-3.3-70b-instruct)
      OPENROUTER_BASE_URL (optional)
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model=model or os.environ.get("OPENROUTER_MODEL"), **kwargs)
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        self.base_url = (base_url or os.environ.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").rstrip("/")
        if not self.api_key:
            raise ProviderConfigurationError("OPENROUTER_API_KEY is required for OpenRouter provider")
        self._default_model = self.model or "meta-llama/llama-3.3-70b-instruct"
        self.model = self._default_model

    async def _complete_once(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
        json_mode: bool = False,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_output_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": os.environ.get("OPENROUTER_HTTP_REFERER", "https://localhost"),
            "X-Title": os.environ.get("OPENROUTER_APP_TITLE", "AgenticResearchEvaluator"),
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()

        choice = data["choices"][0]["message"]
        text = choice.get("content") or ""
        usage = data.get("usage") or {}
        return LLMResponse(text=text, model=data.get("model", self.model), usage=usage, raw=data)

    async def complete_stream(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        self.validate_messages_size(messages)
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_output_tokens,
            "stream": True,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": os.environ.get("OPENROUTER_HTTP_REFERER", "https://localhost"),
            "X-Title": os.environ.get("OPENROUTER_APP_TITLE", "AgenticResearchEvaluator"),
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    chunk = line[6:]
                    if chunk == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk)
                        delta = obj["choices"][0].get("delta") or {}
                        if delta.get("content"):
                            yield delta["content"]
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue
