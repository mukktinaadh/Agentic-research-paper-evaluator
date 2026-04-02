"""Local Ollama OpenAI-compatible API."""

from __future__ import annotations

import os
from typing import Any

import httpx

from ..core.errors import ProviderConfigurationError
from .base import BaseLLMProvider, LLMResponse


class OllamaProvider(BaseLLMProvider):
    """
    Env:
      OLLAMA_BASE_URL (default http://127.0.0.1:11434)
      OLLAMA_MODEL (required for clarity, e.g. llama3.2)
    """

    def __init__(self, *, base_url: str | None = None, model: str | None = None, **kwargs: Any) -> None:
        super().__init__(model=model or os.environ.get("OLLAMA_MODEL"), **kwargs)
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")
        # Default to a commonly installed tag; override with OLLAMA_MODEL.
        self.model = self.model or os.environ.get("OLLAMA_MODEL", "mistral:latest")
        if not self.model:
            raise ProviderConfigurationError("OLLAMA_MODEL is required for Ollama provider")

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
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_output_tokens},
        }
        if json_mode:
            payload["format"] = "json"

        # Local inference can queue behind many parallel agents; allow long reads.
        timeout = httpx.Timeout(900.0, connect=30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()

        text = (data.get("message") or {}).get("content") or ""
        return LLMResponse(text=text, model=self.model, usage={}, raw=data)
