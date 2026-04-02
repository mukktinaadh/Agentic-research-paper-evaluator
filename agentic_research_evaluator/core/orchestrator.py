"""
Async pipeline: scrape → parallel agents → aggregate judgement → raw bundle for reporting.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from ..agents import (
    run_authenticity_agent,
    run_consistency_agent,
    run_factcheck_agent,
    run_grammar_agent,
    run_novelty_agent,
)
from ..core.config import get_settings
from ..core.errors import ScraperError
from ..core.external_sources import build_external_evidence
from ..core.logging_utils import get_logger, log_event
from ..llm_provider import get_llm_provider
from ..llm_provider.base import BaseLLMProvider
from ..llm_provider.ollama import OllamaProvider
from ..scraper.arxiv_scraper import ScrapedPaper, scrape_arxiv


def paper_fingerprint(paper: ScrapedPaper) -> str:
    raw = f"{paper.arxiv_id}|{paper.title}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_executive_judgement(bundle: dict[str, Any]) -> dict[str, Any]:
    """Deterministic PASS/FAIL from agent JSON (tunable thresholds)."""
    c = bundle.get("consistency") or {}
    g = bundle.get("grammar") or {}
    n = bundle.get("novelty") or {}
    f = bundle.get("factcheck") or {}
    a = bundle.get("authenticity") or {}

    score = float(c.get("consistency_score") or 70)
    fab = float(a.get("fabrication_probability") or 0)
    rating = str(g.get("grammar_rating") or "Medium")
    contradictions = c.get("contradictions") or []

    reasons: list[str] = []
    fail = False
    if score < 45:
        fail = True
        reasons.append(f"Low consistency score ({score:.0f}/100).")
    if fab > 45:
        fail = True
        reasons.append(f"Elevated fabrication/misrepresentation risk estimate ({fab:.1f}%).")
    if rating == "Low":
        fail = True
        reasons.append("Grammar/clarity rated Low.")
    if len(contradictions) >= 3:
        fail = True
        reasons.append("Multiple internal contradictions detected.")

    unverified = f.get("unverified_claims") or []
    if len(unverified) > 25:
        reasons.append("Many claims could not be verified from the text alone (informational).")

    verdict = "FAIL" if fail else "PASS"
    if not reasons and verdict == "PASS":
        reasons.append("No major automated red flags; manual review still required.")

    return {
        "verdict": verdict,
        "reasoning": " ".join(reasons),
        "thresholds_note": "Heuristic automation — not a substitute for human peer review.",
    }


@dataclass
class EvaluationResult:
    paper: ScrapedPaper
    agent_outputs: dict[str, Any]
    executive: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)


LogFn = Callable[[str], None]


async def run_evaluation(
    arxiv_url: str,
    *,
    llm: BaseLLMProvider | None = None,
    use_cache: bool = True,
    log: LogFn | None = None,
) -> EvaluationResult:
    logger = get_logger(__name__)
    settings = get_settings()

    def _log(msg: str) -> None:
        if log:
            log(msg)
        log_event(logger, logging.INFO, "evaluation_progress", message_text=msg)

    llm = llm or get_llm_provider()
    _log("Fetching and parsing arXiv paper…")
    try:
        paper = await scrape_arxiv(arxiv_url, use_cache=use_cache)
    except Exception as exc:
        log_event(logger, logging.ERROR, "scrape_failed", arxiv_url=arxiv_url, error=str(exc))
        raise ScraperError(f"Failed to scrape arXiv paper: {exc}") from exc
    fp = paper_fingerprint(paper)
    log_event(
        logger,
        logging.INFO,
        "paper_loaded",
        arxiv_id=paper.arxiv_id,
        title=paper.title,
        provider=type(llm).__name__,
        use_cache=use_cache,
    )
    _log(f"Paper: {paper.title[:80]}…")
    _log("Collecting external literature and factual evidence…")
    external_evidence = await build_external_evidence(
        title=paper.title,
        abstract=paper.abstract_api,
        sections=paper.sections,
        paper_fingerprint=fp,
        use_cache=use_cache,
        max_related_papers=settings.runtime.external_max_related_papers,
    )
    external_context = external_evidence.to_prompt_context()

    def _ollama_serial_agents() -> bool:
        if not isinstance(llm, OllamaProvider):
            return False
        return settings.runtime.ollama_serial_agents

    if _ollama_serial_agents():
        _log("Running agents sequentially (Ollama; set OLLAMA_SERIAL_AGENTS=0 for parallel)…")
        _log("Running consistency agent…")
        consistency_t = await run_consistency_agent(llm, paper.sections, fp, use_cache=use_cache)
        _log("Consistency agent complete.")
        _log("Running grammar agent…")
        grammar_t = await run_grammar_agent(llm, paper.sections, fp, use_cache=use_cache)
        _log("Grammar agent complete.")
        _log("Running novelty agent…")
        novelty_t = await run_novelty_agent(llm, paper.sections, fp, external_context=external_context, use_cache=use_cache)
        _log("Novelty agent complete.")
        _log("Running fact-check agent…")
        fact_t = await run_factcheck_agent(llm, paper.sections, fp, external_context=external_context, use_cache=use_cache)
        _log("Fact-check agent complete.")
        _log("Running authenticity agent…")
        auth_t = await run_authenticity_agent(llm, paper.sections, fp, use_cache=use_cache)
        _log("Authenticity agent complete.")
    else:
        _log("Running agents in parallel (async)…")
        consistency_t, grammar_t, novelty_t, fact_t, auth_t = await asyncio.gather(
            run_consistency_agent(llm, paper.sections, fp, use_cache=use_cache),
            run_grammar_agent(llm, paper.sections, fp, use_cache=use_cache),
            run_novelty_agent(llm, paper.sections, fp, external_context=external_context, use_cache=use_cache),
            run_factcheck_agent(llm, paper.sections, fp, external_context=external_context, use_cache=use_cache),
            run_authenticity_agent(llm, paper.sections, fp, use_cache=use_cache),
        )

    bundle = {
        "consistency": consistency_t,
        "grammar": grammar_t,
        "novelty": novelty_t,
        "factcheck": fact_t,
        "authenticity": auth_t,
    }
    executive = compute_executive_judgement(bundle)
    _log("Aggregation complete.")
    log_event(
        logger,
        logging.INFO,
        "evaluation_complete",
        arxiv_id=paper.arxiv_id,
        verdict=executive.get("verdict"),
        provider=type(llm).__name__,
    )

    return EvaluationResult(
        paper=paper,
        agent_outputs=bundle,
        executive=executive,
        meta={
            "fingerprint": fp,
            "llm_provider": type(llm).__name__,
            "external_evidence": {
                "literature_query": external_evidence.literature_query,
                "fact_queries": external_evidence.fact_queries,
                "related_work_count": len(external_evidence.related_work),
                "fact_snippet_count": len(external_evidence.fact_snippets),
                "related_work": [
                    {
                        "arxiv_id": p.arxiv_id,
                        "title": p.title,
                        "published": p.published,
                        "categories": p.categories,
                    }
                    for p in external_evidence.related_work
                ],
                "fact_snippets": external_evidence.fact_snippets,
            },
        },
    )
