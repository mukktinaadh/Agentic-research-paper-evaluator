"""LLM provider factory driven by LLM_PROVIDER env."""

from __future__ import annotations

import os
from typing import Any

from ..core.errors import ProviderConfigurationError
from .base import BaseLLMProvider, LLMResponse, extract_json_object

__all__ = ["get_llm_provider", "BaseLLMProvider", "LLMResponse", "extract_json_object"]


def get_llm_provider(**overrides: Any) -> BaseLLMProvider:
    """
    LLM_PROVIDER=openrouter | gemini | ollama | mock
    Additional kwargs override provider init (e.g. model=...).
    """
    name = (overrides.pop("provider", None) or os.environ.get("LLM_PROVIDER", "ollama")).lower().strip()
    if name == "openrouter":
        from .openrouter import OpenRouterProvider

        return OpenRouterProvider(**overrides)
    if name == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider(**overrides)
    if name == "ollama":
        from .ollama import OllamaProvider

        return OllamaProvider(**overrides)
    if name == "mock":
        from .mock import MockProvider

        return MockProvider(**overrides)
    raise ProviderConfigurationError(f"Unknown LLM_PROVIDER: {name}. Use openrouter, gemini, ollama, or mock.")
