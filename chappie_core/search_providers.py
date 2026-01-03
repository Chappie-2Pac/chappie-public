from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from chappie_core.network_policy import NetworkPolicy
from chappie_core.search_engine import SearchRecord


FetchFunc = Callable[[str, int, str], Dict[str, Any]]


def _default_fetch(url: str, timeout: int, user_agent: str) -> Dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("SearxNG response is not a JSON object.")
    return payload


class SearxNGProvider:
    name = "searxng"

    def __init__(
        self,
        base_url: str,
        *,
        timeout: int = 15,
        user_agent: str = "ChappieSearch/1.0",
        fetcher: Optional[FetchFunc] = None,
    ) -> None:
        self.base_url = (base_url or "").strip()
        self.timeout = int(timeout)
        self.user_agent = user_agent
        self._fetch = fetcher or _default_fetch

    def search(
        self,
        terms: List[str],
        *,
        limit: int,
        policy: Optional[NetworkPolicy] = None,
    ) -> List[SearchRecord]:
        if not self.base_url or limit <= 0:
            return []
        cleaned = [str(term).strip() for term in terms if str(term).strip()]
        if not cleaned:
            return []

        results: List[SearchRecord] = []
        base = self.base_url.rstrip("/")

        for term in cleaned:
            query = urllib.parse.urlencode({"q": term, "format": "json"})
            url = f"{base}/search?{query}"
            if policy:
                sanitized, _ = policy.check_url(
                    url,
                    context="search_provider:searxng",
                    action="network.search",
                )
                if not sanitized:
                    continue
                url = sanitized

            payload = self._fetch(url, self.timeout, self.user_agent)
            items = payload.get("results", []) if isinstance(payload, dict) else []
            for item in items:
                record = _build_record(item)
                if not record:
                    continue
                if policy:
                    sanitized, _ = policy.check_url(
                        record.url,
                        context="search_provider:searxng",
                        action="network.search",
                    )
                    if not sanitized:
                        continue
                    record = SearchRecord(
                        title=record.title,
                        url=sanitized,
                        score=record.score,
                        source=record.source,
                        metadata=dict(record.metadata),
                    )
                results.append(record)
                if len(results) >= limit:
                    return results
        return results


def _build_record(item: Any) -> Optional[SearchRecord]:
    if not isinstance(item, dict):
        return None
    url = item.get("url")
    title = item.get("title") or url
    if not url or not title:
        return None
    score = item.get("score")
    try:
        score_value = float(score) if score is not None else 0.0
    except (TypeError, ValueError):
        score_value = 0.0
    metadata = {
        "engine": item.get("engine"),
        "content": item.get("content"),
    }
    return SearchRecord(
        title=str(title),
        url=str(url),
        score=score_value,
        source="searxng",
        metadata=metadata,
    )
