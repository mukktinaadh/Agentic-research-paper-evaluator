"""Build Markdown + PDF reports from EvaluationResult."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..core.orchestrator import EvaluationResult
from .formatter import format_markdown_report


def build_markdown(result: EvaluationResult) -> str:
    p = result.paper
    return format_markdown_report(
        p.title,
        p.arxiv_id,
        result.agent_outputs,
        result.executive,
        result.meta,
    )


def _escape_xmlish(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def build_pdf_bytes(result: EvaluationResult) -> bytes:
    """Render a concise PDF (reportlab)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, rightMargin=inch * 0.75, leftMargin=inch * 0.75, topMargin=inch * 0.75, bottomMargin=inch * 0.75)
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "body",
        parent=styles["Normal"],
        fontSize=9,
        leading=11,
        spaceAfter=6,
    )
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=14, spaceAfter=8)
    story: list[Any] = []

    p = result.paper
    ex = result.executive
    ao = result.agent_outputs
    c = ao.get("consistency") or {}
    g = ao.get("grammar") or {}
    n = ao.get("novelty") or {}
    f = ao.get("factcheck") or {}
    a = ao.get("authenticity") or {}

    story.append(Paragraph("Agentic Research Paper Evaluation", h1))
    story.append(Paragraph(_escape_xmlish(p.title[:500]), body))
    story.append(Spacer(1, 0.1 * inch))
    story.append(Paragraph(f"<b>arXiv:</b> {_escape_xmlish(p.arxiv_id)}", body))

    story.append(Paragraph("Executive Summary", h1))
    story.append(Paragraph(f"<b>Verdict:</b> {_escape_xmlish(str(ex.get('verdict', '')))}", body))
    story.append(Paragraph(_escape_xmlish(str(ex.get("reasoning", ""))[:2000]), body))

    story.append(Paragraph("Scores", h1))
    data = [
        ["Metric", "Value"],
        ["Consistency (0–100)", str(c.get("consistency_score", "—"))],
        ["Grammar rating", str(g.get("grammar_rating", "—"))],
        ["Grammar score (0–100)", str(g.get("grammar_score", "—"))],
        ["Fabrication probability (%)", str(a.get("fabrication_probability", "—"))],
    ]
    t = Table(data, colWidths=[3 * inch, 3 * inch])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 0.15 * inch))

    story.append(Paragraph("Novelty", h1))
    story.append(Paragraph(_escape_xmlish(str(n.get("novelty_index", ""))[:3500]), body))

    ext = result.meta.get("external_evidence") or {}
    if ext:
        story.append(Paragraph("External evidence", h1))
        story.append(
            Paragraph(
                _escape_xmlish(
                    f"Related work retrieved: {ext.get('related_work_count', 0)} | "
                    f"Fact snippets retrieved: {ext.get('fact_snippet_count', 0)}"
                ),
                body,
            )
        )

    story.append(Paragraph("Fact check (sample)", h1))
    rows = [["Claim", "Status"]]
    for row in (f.get("fact_check_log") or [])[:15]:
        rows.append([str(row.get("claim", ""))[:120], str(row.get("status", ""))])
    ft = Table(rows, colWidths=[4.2 * inch, 1.3 * inch])
    ft.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    story.append(ft)

    doc.build(story)
    return buf.getvalue()


def write_reports(result: EvaluationResult, out_dir: str | Path) -> tuple[Path, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / f"report_{result.paper.arxiv_id.replace('/', '_')}.md"
    pdf_path = out / f"report_{result.paper.arxiv_id.replace('/', '_')}.pdf"
    md_path.write_text(build_markdown(result), encoding="utf-8")
    pdf_path.write_bytes(build_pdf_bytes(result))
    return md_path, pdf_path
