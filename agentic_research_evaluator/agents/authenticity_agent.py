"""AuthenticityAgent: statistical plausibility, overclaiming, fabrication risk proxy."""

from __future__ import annotations

from typing import Any

from ..llm_provider.base import BaseLLMProvider
from .base_agent import map_reduce_analyze


SYSTEM = """You assess authenticity and epistemic honesty of research claims.
Look for: too-perfect metrics, missing uncertainty, p-hacking language, inconsistent sample sizes,
overclaiming beyond evidence, or suspiciously round numbers.
Be careful: a strong paper with limited excerpt context should not be over-penalized.
Output STRICT JSON:
  "fabrication_probability": number 0-100 (probability of misleading/fabricated reporting; NOT court-grade),
  "statistical_anomalies": [ {"description": string, "severity": "low"|"medium"|"high"} ],
  "overclaiming_flags": [ string ],
  "hedging_assessment": string,
  "integrity_summary": string (2-4 sentences).
JSON only."""


async def run_authenticity_agent(
    llm: BaseLLMProvider,
    sections: dict[str, str],
    paper_fingerprint: str,
    use_cache: bool = True,
) -> dict[str, Any]:
    def map_prompt(ch, n_chunks: int) -> str:
        return (
            f"Chunk {ch.index + 1}/{n_chunks}. Scan for authenticity risks in THIS excerpt.\n"
            "Only report anomalies with a concrete textual basis; avoid vague suspicion.\n\n"
            f"{ch.text}\n\n"
            '{"fabrication_probability":0,"statistical_anomalies":[],"overclaiming_flags":[],"hedging_assessment":"","integrity_summary":""}'
        )

    def reduce_prompt(partials: list[dict[str, Any]]) -> str:
        return (
            "Merge authenticity analyses. fabrication_probability should be evidence-based and conservative; do not inflate it unless multiple concrete risks appear.\n\n"
            + __import__("json").dumps(partials, ensure_ascii=False)
        )

    return await map_reduce_analyze(
        llm,
        agent_name="authenticity",
        cache_namespace="agent_authenticity",
        sections=sections,
        system_prompt=SYSTEM,
        map_user_prompt_builder=map_prompt,
        reduce_user_prompt_builder=reduce_prompt,
        paper_fingerprint=paper_fingerprint,
        use_cache=use_cache,
    )
