"""Shared exception types for clearer runtime behavior."""

from __future__ import annotations


class EvaluatorError(RuntimeError):
    """Base error for evaluator failures."""


class ScraperError(EvaluatorError):
    """Raised when arXiv ingestion fails."""


class ProviderConfigurationError(EvaluatorError):
    """Raised when the chosen LLM provider is misconfigured."""


class LLMRequestError(EvaluatorError):
    """Raised when an LLM request fails after retries."""
