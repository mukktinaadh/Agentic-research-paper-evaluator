"""NoveltyAgent: semantic comparison to typical patterns; optional overlap metric."""

from __future__ import annotations

from typing import Any

from ..core.embeddings import jaccard_ngram_overlap
from ..llm_provider.base import BaseLLMProvider
from .base_agent import map_reduce_analyze


SYSTEM = """You are a senior researcher assessing novelty and contribution.
You may receive external literature evidence containing related arXiv papers and must use it carefully.
Compare the paper's claims against that evidence and against common patterns in the field.
Flag incremental vs potentially breakthrough elements; cite overlaps or distinctions explicitly.
Do not call something breakthrough unless the evidence is strong.
Output STRICT JSON:
  "novelty_index": string (detailed paragraph on novelty/contribution),
  "comparison_to_known_patterns": string (how this resembles or differs from common templates),
  "incremental_vs_breakthrough": "incremental" | "moderate" | "substantial" | "unclear",
  "limitations_of_assessment": string,
  "risks": [ string ] (e.g., overlap with standard architectures),
  "related_work_considered": [ string ],
  "lexical_overlap_proxy": number 0-1 (optional internal estimate of repetition vs abstract).
No markdown outside JSON."""


async def run_novelty_agent(
    llm: BaseLLMProvider,
    sections: dict[str, str],
    paper_fingerprint: str,
    external_context: str = "",
    use_cache: bool = True,
) -> dict[str, Any]:
    abs_t = sections.get("abstract") or ""
    conc = sections.get("conclusion") or ""
    overlap = jaccard_ngram_overlap(abs_t, conc)

    base = await map_reduce_analyze(
        llm,
        agent_name="novelty",
        cache_namespace="agent_novelty",
        sections=sections,
        system_prompt=SYSTEM,
        map_user_prompt_builder=_map_prompt,
        reduce_user_prompt_builder=_reduce_prompt,
        paper_fingerprint=paper_fingerprint,
        use_cache=use_cache,
        shared_context=external_context,
    )
    if isinstance(base, dict):
        base["lexical_overlap_abstract_conclusion"] = round(overlap, 4)
    return base


def _map_prompt(ch, n_chunks: int) -> str:
    return (
        f"Chunk {ch.index + 1}/{n_chunks}. Assess novelty and contribution using this excerpt plus any provided external evidence.\n"
        "Name concrete prior-work overlap or differentiation when possible.\n\n"
        f"{ch.text}\n\n"
        '{"novelty_index":"","comparison_to_known_patterns":"","incremental_vs_breakthrough":"unclear",'
        '"limitations_of_assessment":"","risks":[],"related_work_considered":[],"lexical_overlap_proxy":null}'
    )


def _reduce_prompt(partials: list[dict[str, Any]]) -> str:
    return (
        "Synthesize the novelty assessment into one JSON object. Resolve incremental_vs_breakthrough conservatively and keep only defensible related-work references.\n\n"
        + __import__("json").dumps(partials, ensure_ascii=False)
    )
