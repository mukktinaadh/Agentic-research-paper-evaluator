"""
Optional lightweight novelty signals without external embedding APIs.

Uses character n-gram Jaccard similarity between abstract and conclusion
as a cheap distinctness proxy (supplement to LLM NoveltyAgent).
"""

from __future__ import annotations


def _ngrams(text: str, n: int = 5) -> set[str]:
    t = "".join(text.lower().split())
    if len(t) < n:
        return {t} if t else set()
    return {t[i : i + n] for i in range(0, len(t) - n + 1)}


def jaccard_ngram_overlap(a: str, b: str, n: int = 5) -> float:
    """Returns 0–1; higher means more lexical overlap."""
    sa, sb = _ngrams(a, n), _ngrams(b, n)
    if not sa and not sb:
        return 1.0
    inter = len(sa & sb)
    union = len(sa | sb) or 1
    return inter / union
