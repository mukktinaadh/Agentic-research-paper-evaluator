"""External evidence retrieval for literature comparison and factual grounding."""

from __future__ import annotations

import asyncio
import re
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote

import arxiv
import httpx

from .cache import JSONCache, cache_key
from .logging_utils import get_logger, log_event


def _clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _top_keywords(title: str, abstract: str, *, limit: int = 8) -> list[str]:
    stop = {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into",
        "is", "it", "of", "on", "or", "our", "that", "the", "their", "this", "to",
        "using", "use", "via", "we", "with",
    }
    text = f"{title} {abstract}".lower()
    words = re.findall(r"[a-z][a-z0-9-]{2,}", text)
    counts: dict[str, int] = {}
    for word in words:
        if word in stop or word.isdigit():
            continue
        counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _ in ranked[:limit]]


@dataclass
class RelatedPaper:
    arxiv_id: str
    title: str
    summary: str
    published: str
    categories: list[str]


@dataclass
class ExternalEvidenceBundle:
    related_work: list[RelatedPaper]
    fact_snippets: list[dict[str, str]]
    literature_query: str
    fact_queries: list[str]

    def to_prompt_context(self, *, max_chars: int = 12000) -> str:
        lines = [
            "EXTERNAL EVIDENCE",
            f"Literature query: {self.literature_query or 'n/a'}",
        ]
        if self.related_work:
            lines.append("Related arXiv papers:")
            for idx, paper in enumerate(self.related_work, start=1):
                lines.append(
                    f"{idx}. [{paper.arxiv_id}] {paper.title} | published={paper.published} | "
                    f"categories={', '.join(paper.categories[:3]) or 'n/a'} | summary={paper.summary}"
                )
        if self.fact_snippets:
            lines.append("External factual snippets:")
            for idx, item in enumerate(self.fact_snippets, start=1):
                lines.append(
                    f"{idx}. source={item.get('source', 'unknown')} | query={item.get('query', '')} | "
                    f"title={item.get('title', '')} | snippet={item.get('snippet', '')}"
                )
        text = "\n".join(lines).strip()
        return text[:max_chars]


def _build_literature_query(title: str, abstract: str) -> str:
    keywords = _top_keywords(title, abstract, limit=6)
    if not keywords:
        return title.strip()
    return " AND ".join(f'all:"{word}"' for word in keywords[:4])


def _extract_fact_queries(title: str, abstract: str, sections: dict[str, str]) -> list[str]:
    joined = " ".join([
        title,
        abstract,
        sections.get("abstract", ""),
        sections.get("introduction", "")[:2500],
        sections.get("results", "")[:2500],
    ])
    candidates: list[str] = []
    for match in re.finditer(r"([A-Z][A-Za-z0-9\-\(\) ]{3,80}?(?:dataset|law|theorem|constant|benchmark|equation|algorithm|corpus))", joined):
        candidates.append(_clean_ws(match.group(1)))
    for match in re.finditer(r"\b(19|20)\d{2}\b", joined):
        start = max(0, match.start() - 35)
        end = min(len(joined), match.end() + 55)
        candidates.append(_clean_ws(joined[start:end]))
    for keyword in _top_keywords(title, abstract, limit=5):
        candidates.append(keyword)

    seen: set[str] = set()
    out: list[str] = []
    for item in candidates:
        key = item.lower()
        if len(item) < 4 or key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= 6:
            break
    return out


def _fetch_related_arxiv_sync(query: str, max_results: int) -> list[RelatedPaper]:
    if not query.strip():
        return []
    client = arxiv.Client()
    search = arxiv.Search(query=query, max_results=max_results, sort_by=arxiv.SortCriterion.Relevance)
    papers: list[RelatedPaper] = []
    for paper in client.results(search):
        papers.append(
            RelatedPaper(
                arxiv_id=str(getattr(paper, "entry_id", "")).rsplit("/", 1)[-1] or "",
                title=_clean_ws(paper.title),
                summary=_clean_ws((paper.summary or "")[:700]),
                published=str(paper.published.date()) if getattr(paper, "published", None) else "",
                categories=list(getattr(paper, "categories", []) or []),
            )
        )
    return papers


async def _fetch_wikipedia_summary(client: httpx.AsyncClient, query: str) -> dict[str, str] | None:
    if not query.strip():
        return None
    search_url = f"https://en.wikipedia.org/w/rest.php/v1/search/title?q={quote(query)}&limit=1"
    resp = await client.get(search_url)
    resp.raise_for_status()
    pages = (resp.json() or {}).get("pages") or []
    if not pages:
        return None
    title = pages[0].get("title")
    if not title:
        return None
    detail = await client.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title)}")
    detail.raise_for_status()
    data = detail.json() or {}
    snippet = _clean_ws(data.get("extract") or "")
    if not snippet:
        return None
    return {
        "source": "wikipedia",
        "query": query,
        "title": title,
        "snippet": snippet[:700],
        "url": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
    }


async def build_external_evidence(
    *,
    title: str,
    abstract: str,
    sections: dict[str, str],
    paper_fingerprint: str,
    use_cache: bool = True,
    max_related_papers: int = 5,
) -> ExternalEvidenceBundle:
    logger = get_logger(__name__)
    cache = JSONCache("external_sources")
    key = cache_key("external_evidence", paper_fingerprint)
    if use_cache:
        hit = cache.get(key)
        if hit is not None:
            return ExternalEvidenceBundle(
                related_work=[RelatedPaper(**item) for item in hit.get("related_work", [])],
                fact_snippets=list(hit.get("fact_snippets", [])),
                literature_query=hit.get("literature_query", ""),
                fact_queries=list(hit.get("fact_queries", [])),
            )

    literature_query = _build_literature_query(title, abstract)
    fact_queries = _extract_fact_queries(title, abstract, sections)

    try:
        related_work = await asyncio.to_thread(_fetch_related_arxiv_sync, literature_query, max_related_papers)
    except Exception:
        related_work = []

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            wiki_tasks = [_fetch_wikipedia_summary(client, q) for q in fact_queries[:4]]
            wiki_results = await asyncio.gather(*wiki_tasks, return_exceptions=True)
    except Exception:
        wiki_results = []

    fact_snippets: list[dict[str, str]] = []
    for item in wiki_results:
        if isinstance(item, Exception) or item is None:
            continue
        fact_snippets.append(item)

    bundle = ExternalEvidenceBundle(
        related_work=related_work,
        fact_snippets=fact_snippets,
        literature_query=literature_query,
        fact_queries=fact_queries,
    )
    log_event(
        logger,
        20,
        "external_evidence_built",
        literature_query=literature_query,
        related_work_count=len(related_work),
        fact_snippet_count=len(fact_snippets),
    )
    if use_cache:
        cache.set(
            key,
            {
                "related_work": [asdict(p) for p in related_work],
                "fact_snippets": fact_snippets,
                "literature_query": literature_query,
                "fact_queries": fact_queries,
            },
        )
    return bundle
