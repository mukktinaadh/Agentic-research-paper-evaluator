"""Format evaluation bundles as Markdown."""

from __future__ import annotations

import json
from typing import Any


def format_markdown_report(
    title: str,
    arxiv_id: str,
    agent_outputs: dict[str, Any],
    executive: dict[str, Any],
    meta: dict[str, Any] | None = None,
) -> str:
    meta = meta or {}
    c = agent_outputs.get("consistency") or {}
    g = agent_outputs.get("grammar") or {}
    n = agent_outputs.get("novelty") or {}
    f = agent_outputs.get("factcheck") or {}
    a = agent_outputs.get("authenticity") or {}
    ext = meta.get("external_evidence") or {}

    lines: list[str] = [
        f"# Agentic Research Paper Evaluation",
        f"",
        f"**Paper:** {title}",
        f"**arXiv:** `{arxiv_id}`",
        f"",
        f"## Executive Summary",
        f"",
        f"**Verdict:** **{executive.get('verdict', 'N/A')}**",
        f"",
        f"{executive.get('reasoning', '')}",
        f"",
        f"_{executive.get('thresholds_note', '')}_",
        f"",
        f"## Scores",
        f"",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Consistency Score (0–100) | {c.get('consistency_score', '—')} |",
        f"| Grammar Rating | {g.get('grammar_rating', '—')} |",
        f"| Grammar Score (0–100) | {g.get('grammar_score', '—')} |",
        f"| Fabrication probability (%) | {a.get('fabrication_probability', '—')} |",
        f"",
        f"## Novelty Index",
        f"",
        f"{n.get('novelty_index', '—')}",
        f"",
        f"**vs known patterns:** {n.get('comparison_to_known_patterns', '—')}",
        f"",
        f"**Incremental vs breakthrough:** {n.get('incremental_vs_breakthrough', '—')}",
        f"",
        f"## Fact Check Log",
        f"",
    ]

    if ext:
        lines.extend(
            [
                "## External Evidence",
                "",
                f"**Provider runtime:** {meta.get('llm_provider', 'unknown')}",
                f"**Literature query:** `{ext.get('literature_query', '')}`",
                f"**Related work retrieved:** {ext.get('related_work_count', 0)}",
                f"**Fact snippets retrieved:** {ext.get('fact_snippet_count', 0)}",
                "",
            ]
        )
        related_work = ext.get("related_work") or []
        if related_work:
            lines.append("### Related Work Considered")
            lines.append("")
            for row in related_work[:8]:
                lines.append(
                    f"- [{row.get('arxiv_id', 'n/a')}] {row.get('title', '')} ({row.get('published', 'n/a')})"
                )
            lines.append("")

    log = f.get("fact_check_log") or []
    if log:
        lines.append("| Claim | Status | Notes |")
        lines.append("|-------|--------|-------|")
        for row in log[:50]:
            claim = str(row.get("claim", ""))[:200].replace("|", "\\|")
            st = str(row.get("status", ""))
            notes = str(row.get("notes", ""))[:120].replace("|", "\\|")
            lines.append(f"| {claim} | {st} | {notes} |")
        if len(log) > 50:
            lines.append(f"\n_({len(log) - 50} more rows omitted)_")
    else:
        lines.append("_No structured log entries._")

    lines.extend(
        [
            f"",
            f"### Verified vs unverified (sample)",
            f"",
            f"**Verified (sample):**",
        ]
    )
    for x in (f.get("verified_claims") or [])[:8]:
        lines.append(f"- {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}")
    lines.append("")
    lines.append("**Unverified (sample):**")
    for x in (f.get("unverified_claims") or [])[:8]:
        lines.append(f"- {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}")

    lines.extend(
        [
            f"",
            f"## Consistency & authenticity",
            f"",
            f"**Methodology ↔ results:** {c.get('methodology_results_alignment', '—')}",
            f"",
            f"**Contradictions:**",
        ]
    )
    for x in (c.get("contradictions") or [])[:10]:
        lines.append(f"- {x if isinstance(x, (str, int, float)) else json.dumps(x, ensure_ascii=False)}")
    lines.extend(
        [
            f"",
            f"**Statistical anomalies:**",
        ]
    )
    for x in (a.get("statistical_anomalies") or [])[:10]:
        lines.append(f"- {x}")
    lines.extend(
        [
            f"",
            f"**Overclaiming flags:**",
        ]
    )
    for x in (a.get("overclaiming_flags") or [])[:10]:
        lines.append(f"- {x}")

    lines.extend(
        [
            f"",
            f"## Raw JSON (agents)",
            f"",
            f"```json",
            json.dumps({"agent_outputs": agent_outputs, "meta": meta}, ensure_ascii=False, indent=2)[:25000],
            f"```",
        ]
    )
    return "\n".join(lines)
