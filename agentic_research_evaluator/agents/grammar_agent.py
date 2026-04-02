"""GrammarAgent: tone, clarity, syntax for academic English."""

from __future__ import annotations

from typing import Any

from ..llm_provider.base import BaseLLMProvider
from .base_agent import map_reduce_analyze


SYSTEM = """You are a professional academic editor for research writing.
Evaluate grammar, syntax, clarity, and tone only.
Priorities:
1. Penalize only real language issues, not technical density.
2. Prefer concise issue lists with actionable fixes.
3. Distinguish local sentence-level issues from overall clarity and tone.
Output STRICT JSON with keys:
  "grammar_rating": one of "High", "Medium", "Low",
  "grammar_score": number 0-100,
  "issues": [ {"severity": "minor"|"major", "quote_or_location": string, "fix_suggestion": string} ],
  "clarity_summary": string (2-4 sentences),
  "tone_assessment": string (formal/informal mix, hedging appropriateness).
No text outside JSON."""


async def run_grammar_agent(
    llm: BaseLLMProvider,
    sections: dict[str, str],
    paper_fingerprint: str,
    use_cache: bool = True,
) -> dict[str, Any]:
    def map_prompt(ch, n_chunks: int) -> str:
        return (
            f"Chunk {ch.index + 1}/{n_chunks}. Review language quality ONLY for this excerpt.\n"
            "Return at most 5 issues from this chunk and prioritize the highest-signal ones.\n\n"
            f"{ch.text}\n\n"
            '{"grammar_rating":"High"|"Medium"|"Low","grammar_score":0-100,"issues":[],"clarity_summary":"","tone_assessment":""}'
        )

    def reduce_prompt(partials: list[dict[str, Any]]) -> str:
        return (
            "Merge partial grammar reviews. Final grammar_rating should reflect overall quality, not one isolated typo.\n"
            "Combine and deduplicate issue lists, keeping the most actionable items. Average grammar_score sensibly.\n\nPARTIALS:\n"
            + __import__("json").dumps(partials, ensure_ascii=False)
        )

    return await map_reduce_analyze(
        llm,
        agent_name="grammar",
        cache_namespace="agent_grammar",
        sections=sections,
        system_prompt=SYSTEM,
        map_user_prompt_builder=map_prompt,
        reduce_user_prompt_builder=reduce_prompt,
        paper_fingerprint=paper_fingerprint,
        use_cache=use_cache,
    )
