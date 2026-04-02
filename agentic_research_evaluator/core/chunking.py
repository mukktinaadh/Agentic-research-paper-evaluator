"""
Text chunking with token budget awareness (map-reduce friendly).
Uses conservative char/token ratio to stay under provider limits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..llm_provider.base import DEFAULT_CHARS_PER_TOKEN_ESTIMATE, DEFAULT_MAX_INPUT_TOKENS


@dataclass
class TextChunk:
    index: int
    text: str
    section_hint: str | None = None


def estimate_tokens(text: str, chars_per_token: float = DEFAULT_CHARS_PER_TOKEN_ESTIMATE) -> int:
    return max(1, int(len(text) / chars_per_token))


def chunk_text(
    text: str,
    *,
    max_input_tokens: int = DEFAULT_MAX_INPUT_TOKENS,
    reserve_for_prompt: int = 2000,
    reserve_for_output: int = 4096,
    chars_per_token: float = DEFAULT_CHARS_PER_TOKEN_ESTIMATE,
    section_hint: str | None = None,
) -> list[TextChunk]:
    """
    Split long text so each chunk + overhead stays under max_input_tokens.
    reserve_for_prompt accounts for system instructions in the same call.
    """
    if not text.strip():
        return []

    budget_tokens = max(512, max_input_tokens - reserve_for_prompt - min(reserve_for_output, 2048))
    max_chars = int(budget_tokens * chars_per_token)

    # Paragraph-aware splitting
    paragraphs = re.split(r"\n\s*\n+", text.strip())
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for para in paragraphs:
        plen = len(para) + 2
        if current_len + plen <= max_chars:
            current.append(para)
            current_len += plen
            continue
        if current:
            chunks.append("\n\n".join(current))
            current = []
            current_len = 0
        if len(para) <= max_chars:
            current.append(para)
            current_len = plen
        else:
            # Hard-split very long paragraphs
            start = 0
            while start < len(para):
                end = min(start + max_chars, len(para))
                chunks.append(para[start:end])
                start = end
            current = []
            current_len = 0

    if current:
        chunks.append("\n\n".join(current))

    return [TextChunk(i, c, section_hint) for i, c in enumerate(chunks)]


def merge_chunk_results_json(partials: list[dict], merge_key_strategy: str = "list") -> dict:
    """Shallow merge of JSON dicts from map steps (lists concatenated)."""
    out: dict = {}
    for p in partials:
        for k, v in p.items():
            if k not in out:
                out[k] = v
            elif isinstance(out[k], list) and isinstance(v, list):
                out[k] = out[k] + v
            elif isinstance(out[k], list):
                out[k].append(v)
            elif merge_key_strategy == "list":
                out[k] = [out[k], v]
            else:
                out[k] = v
    return out
