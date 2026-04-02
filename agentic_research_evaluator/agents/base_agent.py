"""Shared map-reduce + JSON helpers for all agents."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from ..core.config import get_settings
from ..llm_provider.ollama import OllamaProvider

from ..core.cache import JSONCache, cache_key
from ..core.chunking import TextChunk, chunk_text, estimate_tokens, merge_chunk_results_json
from ..core.logging_utils import get_logger, log_event
from ..llm_provider.base import BaseLLMProvider, extract_json_object


async def map_reduce_analyze(
    llm: BaseLLMProvider,
    *,
    agent_name: str,
    cache_namespace: str,
    sections: dict[str, str],
    system_prompt: str,
    map_user_prompt_builder: Callable[[TextChunk, int], str],
    reduce_user_prompt_builder: Callable[[list[dict[str, Any]]], str],
    paper_fingerprint: str,
    use_cache: bool = True,
    json_mode: bool = True,
    shared_context: str = "",
) -> dict[str, Any]:
    """
    Map: one LLM call per chunk (cached per chunk hash).
    Reduce: single synthesis call merging partial JSON dicts.
    """
    cache = JSONCache(cache_namespace)
    settings = get_settings()
    logger = get_logger(f"{__name__}.{agent_name}")
    provider_fingerprint = f"{type(llm).__name__}:{getattr(llm, 'model', None) or 'unknown'}:{llm.max_input_tokens}"
    key_base = cache_key(agent_name, paper_fingerprint, provider_fingerprint)
    shared_context_key = shared_context[:4000] if shared_context else ""

    combined = []
    section_char_limit = settings.runtime.section_char_limit or None
    for name in ("abstract", "introduction", "methodology", "results", "conclusion"):
        t = sections.get(name) or ""
        if t.strip():
            if section_char_limit is not None:
                t = t[:section_char_limit]
            combined.append(f"## {name.upper()}\n{t}")

    full_context = "\n\n".join(combined) or (sections.get("full_text") or "")
    chunks = chunk_text(
        full_context,
        max_input_tokens=llm.max_input_tokens,
        reserve_for_prompt=2800 if shared_context else 2200,
        chars_per_token=llm.chars_per_token,
    )
    if settings.runtime.max_chunks > 0:
        chunks = chunks[: settings.runtime.max_chunks]
    if not chunks:
        chunks = [TextChunk(0, (full_context or "").strip() or "No extractable body text.", None)]

    partials: list[dict[str, Any]] = []
    map_max_output_tokens = settings.runtime.map_max_output_tokens
    reduce_max_output_tokens = settings.runtime.reduce_max_output_tokens

    log_event(
        logger,
        logging.INFO,
        "agent_analysis_start",
        agent=agent_name,
        chunks=len(chunks),
        use_cache=use_cache,
        shared_context_chars=len(shared_context),
    )

    async def run_chunk(ch: TextChunk) -> dict[str, Any]:
        ck = cache_key(key_base, str(ch.index), ch.text[:2000], shared_context_key)
        if use_cache:
            hit = cache.get(ck)
            if hit is not None:
                log_event(logger, logging.DEBUG, "agent_chunk_cache_hit", agent=agent_name, chunk_index=ch.index)
                return hit["partial"]

        user = map_user_prompt_builder(ch, len(chunks))
        if shared_context.strip():
            user = f"{shared_context.strip()}\n\n{user}"
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user},
        ]
        # Ensure under limit
        total_chars = sum(len(m["content"]) for m in messages)
        if total_chars > llm.max_input_chars:
            available = max(2000, llm.max_input_chars - len(system_prompt) - len(shared_context) - 1000)
            clipped = ch.text[:available]
            user = map_user_prompt_builder(TextChunk(ch.index, clipped, ch.section_hint), len(chunks))
            if shared_context.strip():
                user = f"{shared_context.strip()}\n\n{user}"
            messages[1]["content"] = user
            total_chars = sum(len(m["content"]) for m in messages)
            if total_chars > llm.max_input_chars:
                raise ValueError(
                    f"{agent_name}: chunk {ch.index} still too large ({total_chars} chars, "
                    f"~{estimate_tokens('x' * total_chars)} tokens)"
                )

        resp = await llm.complete(
            messages,
            temperature=0.15,
            max_output_tokens=map_max_output_tokens,
            json_mode=json_mode,
        )
        try:
            partial = extract_json_object(resp.text) if json_mode else {"raw": resp.text}
        except Exception:
            partial = {"parse_error": True, "snippet": resp.text[:2000]}
        if use_cache:
            cache.set(ck, {"partial": partial})
        return partial

    import asyncio

    def _ollama_serial_chunks() -> bool:
        if not isinstance(llm, OllamaProvider):
            return False
        return settings.runtime.ollama_serial_chunks

    if _ollama_serial_chunks():
        partials = [await run_chunk(c) for c in chunks]
    else:
        partials = await asyncio.gather(*[run_chunk(c) for c in chunks])

    reduce_key = cache_key(key_base, "reduce", json.dumps(partials, sort_keys=True)[:8000], shared_context_key)
    if use_cache:
        hit = cache.get(reduce_key)
        if hit is not None:
            return hit["final"]

    def _slim_partial(item: dict[str, Any]) -> dict[str, Any]:
        raw = json.dumps(item, ensure_ascii=False)
        if len(raw) <= 6000:
            return item
        return {"partial_oversized": True, "preview": raw[:4000]}

    slim = [_slim_partial(p) for p in partials[:40]]

    reduce_user = reduce_user_prompt_builder(slim)
    if shared_context.strip():
        reduce_user = f"{shared_context.strip()}\n\n{reduce_user}"
    max_user = max(8000, llm.max_input_chars - len(system_prompt) - 500)
    if len(reduce_user) > max_user:
        reduce_user = reduce_user[:max_user] + "\n...[truncated for token budget]"

    messages = [
        {"role": "system", "content": system_prompt + "\nYou now MERGE partial analyses into ONE valid JSON object only."},
        {"role": "user", "content": reduce_user},
    ]
    if sum(len(m["content"]) for m in messages) > llm.max_input_chars:
        reduce_user = reduce_user_prompt_builder(slim[:12]) + "\n...[truncated]"
        messages[1]["content"] = reduce_user[:max_user]

    resp = await llm.complete(
        messages,
        temperature=0.1,
        max_output_tokens=reduce_max_output_tokens,
        json_mode=json_mode,
    )
    try:
        final = extract_json_object(resp.text) if json_mode else {"raw": resp.text}
    except Exception:
        final = merge_chunk_results_json(partials)
        final["reduce_parse_error"] = True
        final["raw_excerpt"] = (resp.text or "")[:4000]
    if use_cache:
        cache.set(reduce_key, {"final": final})
    log_event(
        logger,
        logging.INFO,
        "agent_analysis_complete",
        agent=agent_name,
        chunk_count=len(chunks),
        reduce_parse_error=bool(final.get("reduce_parse_error")) if isinstance(final, dict) else False,
    )
    return final
