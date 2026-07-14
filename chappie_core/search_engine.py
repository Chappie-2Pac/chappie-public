from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Protocol

from chappie_core.network_policy import NetworkPolicy


@dataclass(frozen=True)
class SearchRecord:
    title: str
    url: str
    score: float = 0.0
    source: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class SearchProvider(Protocol):
    name: str

    def search(
        self,
        terms: List[str],
        *,
        limit: int,
        policy: Optional[NetworkPolicy] = None,
    ) -> List[SearchRecord]:
        ...


class SearchEngine:
    def __init__(self, providers: Optional[Iterable[SearchProvider]] = None) -> None:
        self._providers: Dict[str, SearchProvider] = {}
        if providers:
            for provider in providers:
                self.register(provider)

    def register(self, provider: SearchProvider) -> None:
        self._providers[provider.name] = provider

    def providers(self) -> List[str]:
        return sorted(self._providers.keys())

    def search(
        self,
        terms: List[str],
        *,
        limit: int = 10,
        provider_names: Optional[List[str]] = None,
        policy: Optional[NetworkPolicy] = None,
    ) -> List[SearchRecord]:
        clean_terms = [term.strip() for term in terms if term and str(term).strip()]
        if not clean_terms:
            return []

        results: List[SearchRecord] = []
        for name, provider in self._iter_providers(provider_names):
            provider_results = provider.search(clean_terms, limit=limit, policy=policy)
            results.extend(self._filter_policy(provider_results, policy, name))

        results.sort(key=lambda record: record.score, reverse=True)
        return results[: max(0, limit)]

    def _iter_providers(
        self, provider_names: Optional[List[str]]
    ) -> Iterable[tuple[str, SearchProvider]]:
        if provider_names:
            for name in provider_names:
                provider = self._providers.get(name)
                if provider:
                    yield name, provider
            return
        for name, provider in self._providers.items():
            yield name, provider

    @staticmethod
    def _filter_policy(
        records: List[SearchRecord],
        policy: Optional[NetworkPolicy],
        provider_name: str,
    ) -> List[SearchRecord]:
        if policy is None:
            return records
        filtered: List[SearchRecord] = []
        for record in records:
            sanitized, reason = policy.check_url(
                record.url,
                context=f"search_engine:{provider_name}",
                action="network.search",
            )
            if not sanitized:
                continue
            filtered.append(
                SearchRecord(
                    title=record.title,
                    url=sanitized,
                    score=record.score,
                    source=record.source,
                    metadata=dict(record.metadata),
                )
            )
        return filtered


class NoopSearchProvider:
    name = "noop"

    def search(
        self,
        terms: List[str],
        *,
        limit: int,
        policy: Optional[NetworkPolicy] = None,
    ) -> List[SearchRecord]:
        return []


class StaticSearchProvider:
    def __init__(self, name: str, records: List[SearchRecord]) -> None:
        self.name = name
        self._records = list(records)

    def search(
        self,
        terms: List[str],
        *,
        limit: int,
        policy: Optional[NetworkPolicy] = None,
    ) -> List[SearchRecord]:
        lowered = [term.lower() for term in terms]
        matches = []
        for record in self._records:
            haystack = f"{record.title} {record.url}".lower()
            if any(term in haystack for term in lowered):
                matches.append(record)
        if limit <= 0:
            return []
        return matches


def build_default_engine() -> SearchEngine:
    return SearchEngine([NoopSearchProvider()])
