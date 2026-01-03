from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import workflows.data_curation_pipeline as pipeline_mod
from chappie_core.search_engine import SearchRecord
from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


class _StubPolicy:
    def __init__(self) -> None:
        self.checked = []

    def check_url(self, url: str, *, context: str = "", action: str = "network.request"):
        self.checked.append((url, context, action))
        return url, None


def test_pipeline_searxng_uses_provider(monkeypatch) -> None:
    seen = {}

    class DummyProvider:
        def __init__(self, base_url: str) -> None:
            seen["base_url"] = base_url

        def search(self, terms, *, limit, policy=None):
            seen["terms"] = terms
            seen["limit"] = limit
            seen["policy"] = policy
            return [
                SearchRecord(
                    title="Searx result",
                    url="https://allowed.example/doc",
                    score=2.0,
                    source="searxng",
                    metadata={"engine": "searx", "content": "snippet"},
                )
            ]

    monkeypatch.setattr(pipeline_mod, "SearxNGProvider", DummyProvider)

    policy = _StubPolicy()
    spec = PipelineSpec(task="test", search_terms=["chappie"], sources=[], network_policy=policy)
    pipeline = DataCurationPipeline(spec)

    results = pipeline._search_searxng("https://searx.local", ["chappie"])

    assert seen["base_url"] == "https://searx.local"
    assert seen["terms"] == ["chappie"]
    assert seen["limit"] == pipeline_mod.OPENWEB_RESULT_LIMIT
    assert seen["policy"] is policy

    assert policy.checked
    url, context, action = policy.checked[0]
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "searx.local"
    assert query.get("q") == ["chappie"]
    assert query.get("format") == ["json"]
    assert context == "search"
    assert action == "network.search"

    assert results == [
        {
            "query": "chappie",
            "title": "Searx result",
            "url": "https://allowed.example/doc",
            "content": "snippet",
            "engine": "searx",
            "score": 2.0,
        }
    ]
