"""Centralized configuration management for the evaluator."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value.strip() if value is not None else default


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class LoggingSettings:
    level: str
    json: bool


@dataclass(frozen=True)
class RetrySettings:
    max_attempts: int
    base_delay_seconds: float
    max_delay_seconds: float


@dataclass(frozen=True)
class RuntimeSettings:
    llm_provider: str
    ollama_serial_agents: bool
    ollama_serial_chunks: bool
    max_chunks: int
    section_char_limit: int
    map_max_output_tokens: int
    reduce_max_output_tokens: int
    external_max_related_papers: int


@dataclass(frozen=True)
class AppSettings:
    logging: LoggingSettings
    retries: RetrySettings
    runtime: RuntimeSettings


def get_settings() -> AppSettings:
    return AppSettings(
        logging=LoggingSettings(
            level=_env_str("EVALUATOR_LOG_LEVEL", "INFO").upper(),
            json=_env_bool("EVALUATOR_LOG_JSON", False),
        ),
        retries=RetrySettings(
            max_attempts=max(1, _env_int("EVALUATOR_LLM_MAX_ATTEMPTS", 3)),
            base_delay_seconds=max(0.1, _env_float("EVALUATOR_LLM_RETRY_BASE_DELAY_SECONDS", 1.0)),
            max_delay_seconds=max(0.5, _env_float("EVALUATOR_LLM_RETRY_MAX_DELAY_SECONDS", 8.0)),
        ),
        runtime=RuntimeSettings(
            llm_provider=_env_str("LLM_PROVIDER", "ollama").lower(),
            ollama_serial_agents=_env_bool("OLLAMA_SERIAL_AGENTS", True),
            ollama_serial_chunks=_env_bool("OLLAMA_SERIAL_CHUNKS", True),
            max_chunks=max(0, _env_int("EVALUATOR_MAX_CHUNKS", 0)),
            section_char_limit=max(0, _env_int("EVALUATOR_SECTION_CHAR_LIMIT", 0)),
            map_max_output_tokens=max(64, _env_int("EVALUATOR_MAP_MAX_OUTPUT_TOKENS", 1536)),
            reduce_max_output_tokens=max(128, _env_int("EVALUATOR_REDUCE_MAX_OUTPUT_TOKENS", 2048)),
            external_max_related_papers=max(1, _env_int("EVALUATOR_EXTERNAL_MAX_RELATED_PAPERS", 5)),
        ),
    )
