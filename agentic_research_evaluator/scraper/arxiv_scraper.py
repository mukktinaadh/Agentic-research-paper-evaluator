"""
arXiv paper ingestion: resolve ID from URL, fetch PDF text, parse sections, optional HTML fallback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import arxiv
import httpx
import pymupdf

from ..core.cache import JSONCache, cache_key
from ..core.errors import ScraperError


ARXIV_ID_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf)/|arXiv:)?(\d{4}\.\d{4,5}(?:v\d+)?|[\w.-]+/\d{7}(?:v\d+)?)",
    re.IGNORECASE,
)


def extract_arxiv_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    m = ARXIV_ID_RE.search(s)
    if not m:
        raise ValueError(f"Could not parse arXiv id from: {url_or_id}")
    return m.group(1)


def _normalize_ws(text: str) -> str:
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _strip_references_block(text: str) -> str:
    """Remove trailing References / Bibliography section when clearly delimited."""
    patterns = [
        r"\n\s*(?:References|Bibliography|REFERENCES)\s*\n[\s\S]*$",
        r"\n\s*\d+\s+References\s*\n[\s\S]*$",
    ]
    for pat in patterns:
        text = re.sub(pat, "\n", text, flags=re.IGNORECASE)
    return text


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    parts: list[str] = []
    for page in doc:
        parts.append(page.get_text("text"))
    doc.close()
    return _normalize_ws("\n".join(parts))


SECTION_HEADERS = [
    ("abstract", re.compile(r"^\s*(?:abstract)\s*$", re.IGNORECASE | re.MULTILINE)),
    ("introduction", re.compile(r"^\s*(?:1\.?\s*)?(?:introduction)\s*$", re.IGNORECASE | re.MULTILINE)),
    ("methodology", re.compile(
        r"^\s*(?:2\.?\s*)?(?:method(?:ology)?|methods|materials?\s+and\s+methods|approach|model)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )),
    ("results", re.compile(
        r"^\s*(?:3\.?\s*)?(?:results?|experiments?|experimental\s+results?|evaluation)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )),
    ("conclusion", re.compile(
        r"^\s*(?:4\.?\s*)?(?:conclusion|conclusions|discussion\s+and\s+conclusion)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )),
]


def parse_sections(full_text: str) -> dict[str, str]:
    """
    Heuristic section split on common headings. Unmatched body goes to 'full_text' buckets.
    """
    text = _strip_references_block(full_text)
    found: dict[str, tuple[int, int]] = {}
    for name, rx in SECTION_HEADERS:
        m = rx.search(text)
        if m:
            found[name] = (m.start(), m.end())

    if not found:
        return {
            "abstract": "",
            "introduction": text[: min(12000, len(text))],
            "methodology": "",
            "results": "",
            "conclusion": text[-8000:] if len(text) > 8000 else "",
            "full_text": text,
        }

    order = sorted(found.items(), key=lambda x: x[1][0])
    sections: dict[str, str] = {k: "" for k in ["abstract", "introduction", "methodology", "results", "conclusion"]}
    for i, (name, (start, header_end)) in enumerate(order):
        end = order[i + 1][1][0] if i + 1 < len(order) else len(text)
        body = text[header_end:end].strip()
        if name in sections:
            sections[name] = body

    # Fill gaps: put middle into methodology/results if empty
    if not sections["methodology"] and sections["introduction"]:
        mid = text[len(sections["introduction"]) : len(text) // 2]
        sections["methodology"] = mid[:15000]
    if not sections["results"]:
        sections["results"] = text[len(text) // 4 : len(text) // 2][-15000:]
    sections["full_text"] = text
    return sections


@dataclass
class ScrapedPaper:
    arxiv_id: str
    title: str
    authors: list[str]
    abstract_api: str
    sections: dict[str, str]
    metadata: dict[str, Any] = field(default_factory=dict)


def fetch_paper_sync(arxiv_id: str) -> ScrapedPaper:
    """Blocking arxiv API + PDF download + parse (wrapped by async orchestrator)."""
    try:
        client = arxiv.Client()
        search = arxiv.Search(id_list=[arxiv_id])
        paper = next(client.results(search))
    except StopIteration as exc:
        raise ScraperError(f"Paper not found on arXiv: {arxiv_id}") from exc
    except Exception as exc:
        raise ScraperError(f"arXiv metadata lookup failed for {arxiv_id}: {exc}") from exc
    title = paper.title
    authors = [a.name for a in paper.authors]
    abstract_api = paper.summary or ""

    try:
        pdf_bytes = httpx.get(f"https://arxiv.org/pdf/{arxiv_id}.pdf", timeout=120.0, follow_redirects=True).content
        raw_text = _extract_pdf_text(pdf_bytes)
    except Exception as exc:
        raise ScraperError(f"PDF download or parse failed for {arxiv_id}: {exc}") from exc
    sections = parse_sections(raw_text)

    if abstract_api and not sections.get("abstract"):
        sections["abstract"] = _normalize_ws(abstract_api)

    return ScrapedPaper(
        arxiv_id=arxiv_id,
        title=title,
        authors=authors,
        abstract_api=abstract_api,
        sections=sections,
        metadata={
            "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}.pdf",
            "published": str(paper.published) if paper.published else "",
            "categories": list(paper.categories) if paper.categories else [],
        },
    )


async def scrape_arxiv(url_or_id: str, *, use_cache: bool = True) -> ScrapedPaper:
    arxiv_id = extract_arxiv_id(url_or_id)
    cache = JSONCache("scraper")
    key = cache_key("scrape", arxiv_id)
    if use_cache:
        hit = cache.get(key)
        if hit:
            return ScrapedPaper(
                arxiv_id=hit["arxiv_id"],
                title=hit["title"],
                authors=hit["authors"],
                abstract_api=hit["abstract_api"],
                sections=hit["sections"],
                metadata=hit.get("metadata", {}),
            )

    import asyncio

    paper = await asyncio.to_thread(fetch_paper_sync, arxiv_id)
    cache.set(
        key,
        {
            "arxiv_id": paper.arxiv_id,
            "title": paper.title,
            "authors": paper.authors,
            "abstract_api": paper.abstract_api,
            "sections": paper.sections,
            "metadata": paper.metadata,
        },
    )
    return paper


def validate_arxiv_url(url: str) -> bool:
    try:
        extract_arxiv_id(url)
        return True
    except ValueError:
        return False
