"""
Streamlit UI: arXiv URL → progress logs → Markdown report + PDF download.
Run from workspace root:
  streamlit run agentic_research_evaluator/ui/app.py
"""

from __future__ import annotations

import sys
import os
from pathlib import Path
from contextlib import contextmanager

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st
from dotenv import load_dotenv

load_dotenv(_ROOT / ".env")
load_dotenv(_ROOT / "agentic_research_evaluator" / ".env")
load_dotenv()

from agentic_research_evaluator.core.logging_utils import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)


@contextmanager
def temporary_env(overrides: dict[str, str | None]):
    original = {key: os.environ.get(key) for key in overrides}
    try:
        for key, value in overrides.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _run() -> None:
    st.set_page_config(page_title="Agentic Research Evaluator", layout="wide")
    st.title("Agentic Research Paper Evaluator")
    st.caption("Automated multi-agent peer-review simulation for arXiv papers (not a substitute for human review).")

    url = st.text_input("arXiv URL or ID", placeholder="https://arxiv.org/abs/1706.03762")
    fast_mode = st.checkbox("Fast local debug mode", value=True, help="Caps chunk count and output length to make local Ollama runs much faster.")
    col1, _ = st.columns([1, 3])
    go = col1.button("Evaluate Paper", type="primary")

    if not go:
        return
    if not url.strip():
        st.warning("Enter an arXiv URL or ID.")
        return

    from agentic_research_evaluator.core.orchestrator import run_evaluation
    from agentic_research_evaluator.report.generator import build_markdown, build_pdf_bytes

    log_box = st.empty()
    logs: list[str] = []

    def log(msg: str) -> None:
        logs.append(msg)
        log_box.code("\n".join(logs[-40:]))

    try:
        import asyncio

        overrides = {}
        if fast_mode:
            overrides = {
                "EVALUATOR_MAX_CHUNKS": "1",
                "EVALUATOR_SECTION_CHAR_LIMIT": "1400",
                "EVALUATOR_MAP_MAX_OUTPUT_TOKENS": "350",
                "EVALUATOR_REDUCE_MAX_OUTPUT_TOKENS": "500",
                "EVALUATOR_EXTERNAL_MAX_RELATED_PAPERS": "2",
            }
        with temporary_env(overrides):
            result = asyncio.run(run_evaluation(url.strip(), use_cache=True, log=log))
    except Exception as e:
        logger.exception("UI evaluation failed")
        st.error(str(e))
        return

    md = build_markdown(result)
    pdf = build_pdf_bytes(result)
    ext = result.meta.get("external_evidence") or {}

    st.success(f"Verdict: **{result.executive.get('verdict', '')}** — {result.executive.get('reasoning', '')}")
    if ext:
        with st.expander("External evidence used", expanded=True):
            st.write(
                {
                    "literature_query": ext.get("literature_query", ""),
                    "fact_queries": ext.get("fact_queries", []),
                    "related_work_count": ext.get("related_work_count", 0),
                    "fact_snippet_count": ext.get("fact_snippet_count", 0),
                }
            )
            related = ext.get("related_work") or []
            if related:
                st.markdown("**Related work**")
                st.dataframe(related, use_container_width=True)
            snippets = ext.get("fact_snippets") or []
            if snippets:
                st.markdown("**Fact snippets**")
                st.dataframe(snippets, use_container_width=True)
    st.markdown(md[:120000] if len(md) > 120000 else md)

    st.download_button(
        "Download PDF report",
        data=pdf,
        file_name=f"report_{result.paper.arxiv_id.replace('/', '_')}.pdf",
        mime="application/pdf",
    )
    st.download_button(
        "Download Markdown report",
        data=md,
        file_name=f"report_{result.paper.arxiv_id.replace('/', '_')}.md",
        mime="text/markdown",
    )


if __name__ == "__main__":
    _run()
