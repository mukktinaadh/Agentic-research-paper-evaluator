"""Google Gemini provider via google-generativeai (async wrapper)."""

from __future__ import annotations

import asyncio
import os
from typing import Any

import google.generativeai as genai

from ..core.errors import ProviderConfigurationError
from .base import BaseLLMProvider, LLMResponse


def _messages_to_gemini(messages: list[dict[str, str]]) -> tuple[str | None, str]:
    system_parts: list[str] = []
    user_parts: list[str] = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if role == "system":
            system_parts.append(content)
        elif role == "user":
            user_parts.append(content)
        else:
            user_parts.append(f"[{role}]\n{content}")
    system = "\n".join(system_parts) if system_parts else None
    user = "\n\n".join(user_parts)
    return system, user


class GeminiProvider(BaseLLMProvider):
    """
    Env:
      GEMINI_API_KEY (or GOOGLE_API_KEY)
      GEMINI_MODEL (optional, default gemini-2.0-flash)
    """

    def __init__(self, *, api_key: str | None = None, model: str | None = None, **kwargs: Any) -> None:
        super().__init__(model=model or os.environ.get("GEMINI_MODEL"), **kwargs)
        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise ProviderConfigurationError("GEMINI_API_KEY or GOOGLE_API_KEY is required for Gemini provider")
        genai.configure(api_key=key)
        self._model_name = self.model or os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        self.model = self._model_name
        self._gen_model = genai.GenerativeModel(self._model_name)

    async def _complete_once(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
        json_mode: bool = False,
    ) -> LLMResponse:
        system, user = _messages_to_gemini(messages)
        if system:
            full = f"{system}\n\n{user}"
        else:
            full = user

        generation_config = genai.types.GenerationConfig(
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            response_mime_type="application/json" if json_mode else "text/plain",
        )

        def _call() -> Any:
            return self._gen_model.generate_content(full, generation_config=generation_config)

        resp = await asyncio.to_thread(_call)
        text = ""
        if resp.candidates:
            for part in resp.candidates[0].content.parts:
                text += getattr(part, "text", "") or ""
        usage = {}
        if hasattr(resp, "usage_metadata") and resp.usage_metadata:
            um = resp.usage_metadata
            usage = {
                "prompt_token_count": getattr(um, "prompt_token_count", None),
                "candidates_token_count": getattr(um, "candidates_token_count", None),
            }
        return LLMResponse(text=text or "", model=self._model_name, usage=usage, raw=resp)
