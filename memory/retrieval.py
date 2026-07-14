from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .schemas import MemoryRecord


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9]{3,}", text.lower())


def _normalize_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except Exception:
        return str(value)


def _score(query_tokens: Sequence[str], text_tokens: Sequence[str]) -> float:
    if not query_tokens or not text_tokens:
        return 0.0
    query_set = set(query_tokens)
    text_set = set(text_tokens)
    overlap = query_set.intersection(text_set)
    if not overlap:
        return 0.0
    return len(overlap) / max(1, len(query_set))


def search_records(
    records: Iterable[MemoryRecord],
    query: str,
    *,
    limit: int = 5,
    min_score: float = 0.1,
    max_snippet_chars: int = 240,
) -> List[Dict[str, Any]]:
    query_tokens = _tokenize(query)
    scored: List[Tuple[float, MemoryRecord, str]] = []
    for record in records:
        content = _normalize_content(record.content)
        text_tokens = _tokenize(content)
        score = _score(query_tokens, text_tokens)
        if score < min_score:
            continue
        snippet = content.strip().replace("\n", " ")
        if max_snippet_chars > 0 and len(snippet) > max_snippet_chars:
            snippet = snippet[: max_snippet_chars].rstrip() + "…"
        scored.append((score, record, snippet))

    scored.sort(key=lambda item: (-item[0], -item[1].importance, item[1].created_at))
    results: List[Dict[str, Any]] = []
    for score, record, snippet in scored[: max(0, limit)]:
        results.append(
            {
                "id": record.id,
                "level": record.level,
                "importance": record.importance,
                "score": round(score, 3),
                "snippet": snippet,
                "metadata": record.metadata,
            }
        )
    return results


def build_memory_context(
    results: List[Dict[str, Any]],
    *,
    max_chars: int = 1200,
) -> str:
    if not results:
        return ""
    lines = []
    for item in results:
        line = (
            f"- [{item.get('level')}|{item.get('score')}] "
            f"{item.get('id')}: {item.get('snippet')}"
        )
        lines.append(line)
    payload = "\n".join(lines)
    if max_chars > 0 and len(payload) > max_chars:
        payload = payload[:max_chars].rstrip() + "…"
    return payload


def search_memory(
    *,
    stm: Iterable[MemoryRecord],
    mtm: Iterable[MemoryRecord],
    ltm: Iterable[MemoryRecord],
    query: str,
    limit: int = 5,
    levels: Optional[Sequence[str]] = None,
    min_score: float = 0.1,
) -> List[Dict[str, Any]]:
    selected = []
    allowed = {level.lower() for level in (levels or ["stm", "mtm", "ltm"])}
    if "stm" in allowed:
        selected.extend(list(stm))
    if "mtm" in allowed:
        selected.extend(list(mtm))
    if "ltm" in allowed:
        selected.extend(list(ltm))
    return search_records(
        selected,
        query,
        limit=limit,
        min_score=min_score,
    )
