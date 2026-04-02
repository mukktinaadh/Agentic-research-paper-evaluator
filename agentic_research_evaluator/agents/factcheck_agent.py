"""FactCheckAgent: extract quantitative claims and compare against external evidence when available."""

from __future__ import annotations

from typing import Any

from ..llm_provider.base import BaseLLMProvider
from .base_agent import map_reduce_analyze


SYSTEM = """You are a rigorous fact-check assistant for scientific papers.
You may receive external factual evidence snippets alongside the paper text. Use those snippets carefully.
For each notable claim (numbers, dates, formulas, performance metrics), classify as externally_supported,
verified_internally, plausible, unverified_speculative, or contradictory.
Only mark externally_supported when the external evidence actually matches the claim.
Output STRICT JSON:
  "verified_claims": [ {"claim": string, "rationale": string} ],
  "unverified_claims": [ {"claim": string, "reason": string} ],
  "fact_check_log": [ {"claim": string, "status": "externally_supported"|"verified_internally"|"plausible"|"unverified_speculative"|"contradictory", "notes": string} ],
  "formula_or_constant_flags": [ string ],
  "external_sources_used": [ string ]
No prose outside JSON."""


async def run_factcheck_agent(
    llm: BaseLLMProvider,
    sections: dict[str, str],
    paper_fingerprint: str,
    external_context: str = "",
    use_cache: bool = True,
) -> dict[str, Any]:
    def map_prompt(ch, n_chunks: int) -> str:
        return (
            f"Chunk {ch.index + 1}/{n_chunks}. Extract and classify the highest-value factual claims in THIS excerpt only.\n"
            "Prioritize quantitative claims, benchmark results, historical references, formulas, and named datasets. Keep the output compact.\n\n"
            f"{ch.text}\n\n"
            '{"verified_claims":[],"unverified_claims":[],"fact_check_log":[],"formula_or_constant_flags":[],"external_sources_used":[]}'
        )

    def reduce_prompt(partials: list[dict[str, Any]]) -> str:
        return (
            "Merge claim lists and deduplicate by meaning. If the same claim appears with conflicting statuses, keep the most conservative status and mention the conflict in notes.\n\n"
            + __import__("json").dumps(partials, ensure_ascii=False)
        )

    return await map_reduce_analyze(
        llm,
        agent_name="factcheck",
        cache_namespace="agent_factcheck",
        sections=sections,
        system_prompt=SYSTEM,
        map_user_prompt_builder=map_prompt,
        reduce_user_prompt_builder=reduce_prompt,
        paper_fingerprint=paper_fingerprint,
        use_cache=use_cache,
        shared_context=external_context,
    )
