from __future__ import annotations

from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def test_search_scoring_orders_results() -> None:
    spec = PipelineSpec(task="x", search_terms=["python"], sources=[])
    pipeline = DataCurationPipeline(spec)
    results = [
        {"title": "Random topic", "url": "http://example.com/other"},
        {"title": "Python guide", "url": "http://example.com/guide.pdf"},
    ]
    scored = pipeline._score_search_results(results)
    assert scored[0]["title"] == "Python guide"
    assert scored[0]["score"] >= scored[1]["score"]


def test_search_score_filter_min() -> None:
    spec = PipelineSpec(task="x", search_terms=["python"], sources=[])
    spec.search_score_mode = "filter"
    spec.search_score_min = 1.6
    pipeline = DataCurationPipeline(spec)
    results = [
        {"title": "Random topic", "url": "http://example.com/other"},
        {"title": "Python tutorial", "url": "http://example.com/tutorial"},
        {"title": "Python guide", "url": "http://example.com/guide.pdf"},
    ]
    filtered, summary = pipeline._apply_search_score_policy(results)
    assert summary["mode"] in {"rank+filter", "rank+filter+topk"}
    assert len(filtered) == 1
    assert filtered[0]["title"] == "Python guide"


def test_search_score_top_k() -> None:
    spec = PipelineSpec(task="x", search_terms=["python"], sources=[])
    spec.search_score_mode = "topk"
    spec.search_score_top_k = 1
    pipeline = DataCurationPipeline(spec)
    results = [
        {"title": "Python tutorial", "url": "http://example.com/tutorial"},
        {"title": "Python guide", "url": "http://example.com/guide.pdf"},
        {"title": "Random topic", "url": "http://example.com/other"},
    ]
    filtered, summary = pipeline._apply_search_score_policy(results)
    assert summary["mode"] in {"rank+topk", "rank+filter+topk"}
    assert len(filtered) == 1
