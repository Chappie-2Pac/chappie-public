from chappie_core.network_policy import NetworkPolicy
from chappie_core.search_engine import SearchEngine, SearchRecord, StaticSearchProvider


def test_search_engine_filters_by_network_policy():
    records = [
        SearchRecord(title="Allowed", url="https://allowed.example/doc", score=1.0),
        SearchRecord(title="Blocked", url="https://blocked.example/doc", score=2.0),
    ]
    engine = SearchEngine([StaticSearchProvider("static", records)])
    policy = NetworkPolicy(
        allow_https=True,
        allow_http=False,
        allow_localhost=False,
        allow_private=False,
        allow_hosts=["allowed.example"],
    )

    results = engine.search(["doc"], policy=policy)

    assert len(results) == 1
    assert results[0].url.startswith("https://allowed.example")


def test_search_engine_applies_limit_and_sorting():
    records = [
        SearchRecord(title="Low", url="https://allowed.example/low", score=1.0),
        SearchRecord(title="High", url="https://allowed.example/high", score=9.0),
        SearchRecord(title="Mid", url="https://allowed.example/mid", score=5.0),
    ]
    engine = SearchEngine([StaticSearchProvider("static", records)])
    policy = NetworkPolicy(allow_https=True, allow_http=False)

    results = engine.search(["allowed"], policy=policy, limit=2)

    assert [record.title for record in results] == ["High", "Mid"]
