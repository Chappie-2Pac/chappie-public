from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set


def _tokenize(text: str) -> Set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", text.lower()) if token}


def _hash_text(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _score_tokens(query_tokens: Set[str], entry_tokens: Set[str]) -> float:
    if not query_tokens or not entry_tokens:
        return 0.0
    overlap = len(query_tokens & entry_tokens)
    return overlap / max(1, len(query_tokens))


@dataclass
class KnowledgeBaseEntry:
    entry_id: str
    text: str
    keywords: List[str]
    source: Optional[str] = None
    title: Optional[str] = None
    kind: str = "note"
    created_at: Optional[str] = None


class KnowledgeBase:
    def __init__(
        self,
        path: Path,
        *,
        max_entries: int = 5000,
        min_score: float = 0.05,
    ) -> None:
        self.path = Path(path)
        self.max_entries = max(1, int(max_entries))
        self.min_score = float(min_score)
        self._entries: List[Dict[str, Any]] = []
        self._last_mtime: Optional[float] = None

    def load(self) -> None:
        if not self.path.exists():
            self._entries = []
            self._last_mtime = None
            return
        mtime = self.path.stat().st_mtime
        if self._last_mtime is not None and mtime == self._last_mtime:
            return
        self._entries = list(self._read_entries(limit=self.max_entries))
        self._last_mtime = mtime

    def search(self, query: str, *, top_k: int = 3) -> List[Dict[str, Any]]:
        self.load()
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []
        hits: List[Dict[str, Any]] = []
        for entry in self._entries:
            score = _score_tokens(query_tokens, entry["tokens"])
            if score < self.min_score:
                continue
            hits.append(
                {
                    "id": entry["id"],
                    "title": entry.get("title"),
                    "text": entry.get("text") or "",
                    "keywords": entry.get("keywords") or [],
                    "source": entry.get("source"),
                    "kind": entry.get("kind") or "note",
                    "created_at": entry.get("created_at"),
                    "score": round(score, 4),
                }
            )
        hits.sort(key=lambda item: item.get("score", 0.0), reverse=True)
        if top_k > 0:
            hits = hits[:top_k]
        return hits

    def _read_entries(self, *, limit: int) -> Iterable[Dict[str, Any]]:
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if limit <= 0:
                    break
                raw = line.strip()
                if not raw:
                    continue
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                text = str(payload.get("text") or "").strip()
                if not text:
                    continue
                keywords = payload.get("keywords") or []
                if not isinstance(keywords, list):
                    keywords = []
                tokens = _tokenize(" ".join([text, " ".join(str(k) for k in keywords)]))
                entry_id = str(payload.get("id") or _hash_text(text))
                yield {
                    "id": entry_id,
                    "text": text,
                    "keywords": [str(k) for k in keywords if str(k).strip()],
                    "source": payload.get("source"),
                    "title": payload.get("title"),
                    "kind": payload.get("kind") or payload.get("type") or "note",
                    "created_at": payload.get("created_at"),
                    "tokens": tokens,
                }
                limit -= 1

