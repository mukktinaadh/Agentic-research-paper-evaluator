"""File-backed JSON cache for scraper output and agent partials."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


def _project_cache_dir() -> Path:
    raw = (os.environ.get("EVALUATOR_CACHE_DIR") or "").strip()
    if raw:
        base = Path(raw).expanduser().resolve()
        if base.is_dir():
            return base / "agentic_research_evaluator"
    return Path(__file__).resolve().parent.parent / ".cache"


class JSONCache:
    def __init__(self, namespace: str = "default") -> None:
        self.root = _project_cache_dir() / namespace
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.root / f"{safe}.json"

    def get(self, key: str) -> Any | None:
        p = self._path(key)
        if not p.is_file():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def set(self, key: str, value: Any) -> None:
        p = self._path(key)
        p.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def cache_key(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x1e")
    return h.hexdigest()
