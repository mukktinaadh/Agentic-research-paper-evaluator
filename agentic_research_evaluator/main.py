#!/usr/bin/env python3
"""CLI entry: evaluate an arXiv URL and write Markdown + PDF reports."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from dotenv import load_dotenv

load_dotenv(_ROOT / ".env")
load_dotenv(_ROOT / "agentic_research_evaluator" / ".env")
load_dotenv()

from agentic_research_evaluator.core.logging_utils import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)


async def _main_async() -> None:
    from agentic_research_evaluator.core.orchestrator import run_evaluation
    from agentic_research_evaluator.report.generator import write_reports

    parser = argparse.ArgumentParser(description="Agentic Research Paper Evaluator (arXiv)")
    parser.add_argument("arxiv_url", help="arXiv URL or id, e.g. https://arxiv.org/abs/1706.03762")
    parser.add_argument(
        "-o",
        "--out",
        default="evaluation_output",
        help="Output directory for report .md and .pdf",
    )
    parser.add_argument("--no-cache", action="store_true", help="Disable disk cache")
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Debug-friendly mode: cap chunks and shrink output token budgets for faster local runs",
    )
    args = parser.parse_args()

    if args.fast:
        os.environ.setdefault("EVALUATOR_MAX_CHUNKS", "1")
        os.environ.setdefault("EVALUATOR_SECTION_CHAR_LIMIT", "1400")
        os.environ.setdefault("EVALUATOR_MAP_MAX_OUTPUT_TOKENS", "350")
        os.environ.setdefault("EVALUATOR_REDUCE_MAX_OUTPUT_TOKENS", "500")
        os.environ.setdefault("EVALUATOR_EXTERNAL_MAX_RELATED_PAPERS", "2")

    try:
        result = await run_evaluation(args.arxiv_url, use_cache=not args.no_cache, log=print)
        md, pdf = write_reports(result, args.out)
    except Exception as exc:
        logger.exception("CLI evaluation failed")
        raise SystemExit(str(exc)) from exc

    print(f"\nWrote:\n  {md}\n  {pdf}")


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
