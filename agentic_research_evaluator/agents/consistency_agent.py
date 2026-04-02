"""ConsistencyAgent: methodology vs results, internal contradictions."""

from __future__ import annotations

from typing import Any

from ..llm_provider.base import BaseLLMProvider
from .base_agent import map_reduce_analyze


SYSTEM = """You are an expert peer reviewer for ML/CS/STEM papers.
Focus ONLY on logical consistency.
Priorities:
1. Check whether methods, datasets, metrics, and experimental setup can plausibly support the claimed results.
2. Flag contradictions, missing bridge steps, or conclusions that overreach the evidence.
3. Be conservative: do not invent contradictions when evidence is thin.
Output STRICT JSON with keys:
  "consistency_score": number 0-100 (100=fully consistent),
  "contradictions": [ {"section_hint": string, "description": string} ],
  "methodology_results_alignment": string (2-5 sentences),
  "evidence_gaps": [ string ],
  "notes": string (brief).
No markdown outside JSON."""


async def run_consistency_agent(
    llm: BaseLLMProvider,
    sections: dict[str, str],
    paper_fingerprint: str,
    use_cache: bool = True,
) -> dict[str, Any]:
    def map_prompt(ch, n_chunks: int) -> str:
        return (
            f"Partial document chunk {ch.index + 1}/{n_chunks} (section hint: {ch.section_hint or 'mixed'}).\n"
            "Assess only the evidence in this chunk. Extract concrete method/result mismatches, contradictions, or missing support.\n"
            "If there are no issues, say so briefly and keep the score high.\n\n"
            f"{ch.text}\n\n"
            'Respond with JSON: {"consistency_score": 0-100, "contradictions": [], '
            '"methodology_results_alignment": "", "evidence_gaps": [], "notes": ""}'
        )

    def reduce_prompt(partials: list[dict[str, Any]]) -> str:
        return (
            "Merge these partial consistency analyses into a single JSON object.\n"
            "Reconcile scores conservatively: use the minimum score only when a material contradiction is supported by multiple partials; otherwise use a weighted average.\n"
            "Deduplicate contradictions by meaning and preserve only concrete issues.\n\nPARTIALS:\n"
            + __import__("json").dumps(partials, ensure_ascii=False)
        )

    return await map_reduce_analyze(
        llm,
        agent_name="consistency",
        cache_namespace="agent_consistency",
        sections=sections,
        system_prompt=SYSTEM,
        map_user_prompt_builder=map_prompt,
        reduce_user_prompt_builder=reduce_prompt,
        paper_fingerprint=paper_fingerprint,
        use_cache=use_cache,
    )
