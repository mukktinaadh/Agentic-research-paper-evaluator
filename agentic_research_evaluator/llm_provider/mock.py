"""Deterministic smoke-test provider for UI and pipeline validation."""

from __future__ import annotations

import json
from typing import Any

from .base import BaseLLMProvider, LLMResponse


class MockProvider(BaseLLMProvider):
    def __init__(self, *, model: str | None = None, **kwargs: Any) -> None:
        super().__init__(model=model or "mock-evaluator-v1", **kwargs)
        self.model = model or "mock-evaluator-v1"

    async def _complete_once(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
        json_mode: bool = False,
    ) -> LLMResponse:
        system = "\n".join(m.get("content", "") for m in messages if m.get("role") == "system")
        user = "\n".join(m.get("content", "") for m in messages if m.get("role") == "user")
        payload = self._build_payload(system=system, user=user)
        text = json.dumps(payload) if json_mode else str(payload)
        return LLMResponse(text=text, model=self.model, usage={"mock": True}, raw=payload)

    def _build_payload(self, *, system: str, user: str) -> dict[str, Any]:
        if "LOGICAL CONSISTENCY" in system:
            return {
                "consistency_score": 82,
                "contradictions": [],
                "methodology_results_alignment": "The described method broadly supports the reported outcomes. Evidence appears directionally aligned in the sampled sections.",
                "evidence_gaps": ["Ablation details are limited in the sampled excerpts."],
                "notes": "Mock provider output for smoke testing.",
            }
        if "professional academic editor" in system:
            return {
                "grammar_rating": "High",
                "grammar_score": 88,
                "issues": [{"severity": "minor", "quote_or_location": "sampled excerpt", "fix_suggestion": "Tighten a few long sentences."}],
                "clarity_summary": "The writing is generally clear and professional in the sampled text.",
                "tone_assessment": "Formal academic tone with acceptable hedging.",
            }
        if "assessing NOVELTY" in system:
            return {
                "novelty_index": "External related-work evidence suggests the paper is influential and meaningfully differentiated, though some ideas build on established attention mechanisms.",
                "comparison_to_known_patterns": "The sampled claims diverge from RNN/CNN-era sequence modeling patterns and align with transformer-style innovation.",
                "incremental_vs_breakthrough": "substantial",
                "limitations_of_assessment": "Mock provider does not perform true semantic reasoning.",
                "risks": ["Novelty assessment should be confirmed with a stronger model."],
                "related_work_considered": self._extract_related_titles(user),
                "lexical_overlap_proxy": 0.21,
            }
        if "rigorous fact-check assistant" in system:
            return {
                "verified_claims": [{"claim": "The paper proposes an attention-centric sequence model.", "rationale": "Supported by sampled paper text and external context."}],
                "unverified_claims": [{"claim": "All benchmark gains are definitive.", "reason": "Would require stronger external benchmarking validation."}],
                "fact_check_log": [
                    {"claim": "The model replaces recurrence with attention.", "status": "externally_supported", "notes": "Matches sampled external literature context."},
                    {"claim": "Performance gains generalize universally.", "status": "plausible", "notes": "Needs broader comparative verification."},
                ],
                "formula_or_constant_flags": [],
                "external_sources_used": ["mock external evidence bundle"],
            }
        if "assess authenticity" in system:
            return {
                "fabrication_probability": 12,
                "statistical_anomalies": [],
                "overclaiming_flags": ["A few claims should still be manually checked against full experiments."],
                "hedging_assessment": "Hedging appears mostly appropriate in the sampled text.",
                "integrity_summary": "No strong fabrication signals appear in this smoke-test evaluation.",
            }
        return {"raw": "mock"}

    def _extract_related_titles(self, user: str) -> list[str]:
        out: list[str] = []
        for line in user.splitlines():
            if line[:2].isdigit() and "]" in line:
                out.append(line[:140])
        return out[:5]
