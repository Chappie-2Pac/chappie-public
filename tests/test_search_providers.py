from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from chappie_core.network_policy import NetworkPolicy
from chappie_core.search_providers import SearxNGProvider


def test_searxng_provider_builds_records_and_limits():
    called: dict = {}

    def fetcher(url: str, timeout: int, user_agent: str):
        called["url"] = url
        called["timeout"] = timeout
        called["user_agent"] = user_agent
        return {
            "results": [
                {
                    "url": "https://example.com/a",
                    "title": "A title",
                    "score": 2.5,
                    "engine": "searx",
                },
                {"url": "https://example.com/b", "title": "B title", "score": 1.0},
            ]
        }

    provider = SearxNGProvider(
        "https://searx.local",
        timeout=7,
        user_agent="TestUA/1.0",
        fetcher=fetcher,
    )
    policy = NetworkPolicy(allow_https=True, allow_localhost=True)

    results = provider.search(["test"], limit=1, policy=policy)

    assert [record.title for record in results] == ["A title"]
    parsed = urlsplit(called["url"])
    query = parse_qs(parsed.query)
    assert parsed.netloc == "searx.local"
    assert query.get("q") == ["test"]
    assert query.get("format") == ["json"]
    assert called["timeout"] == 7
    assert called["user_agent"] == "TestUA/1.0"


def test_searxng_provider_respects_policy_on_query_url():
    called = {"count": 0}

    def fetcher(url: str, timeout: int, user_agent: str):
        called["count"] += 1
        return {"results": []}

    provider = SearxNGProvider("https://blocked.example", fetcher=fetcher)
    policy = NetworkPolicy(
        allow_https=True,
        allow_http=False,
        allow_localhost=False,
        allow_private=False,
        allow_hosts=["allowed.example"],
    )

    results = provider.search(["test"], limit=5, policy=policy)

    assert results == []
    assert called["count"] == 0


def test_searxng_provider_requires_policy_before_network_call():
    called = {"count": 0}

    def fetcher(url: str, timeout: int, user_agent: str):
        called["count"] += 1
        return {"results": []}

    provider = SearxNGProvider("https://searx.example", fetcher=fetcher)

    try:
        provider.search(["test"], limit=5)
    except ValueError as exc:
        assert "Network policy" in str(exc)
    else:
        raise AssertionError("SearxNG must fail closed without a network policy")

    assert called["count"] == 0


def test_searxng_provider_filters_result_urls():
    def fetcher(url: str, timeout: int, user_agent: str):
        return {
            "results": [
                {"url": "https://allowed.example/doc", "title": "Allowed", "score": 1.0},
                {"url": "http://blocked.example/doc", "title": "Blocked", "score": 9.0},
            ]
        }

    provider = SearxNGProvider("https://searx.example", fetcher=fetcher)
    policy = NetworkPolicy(allow_https=True, allow_http=False)

    results = provider.search(["doc"], limit=10, policy=policy)

    assert [record.title for record in results] == ["Allowed"]
