from __future__ import annotations

from chappie_core.pipeline_builder import PipelineBuilder


def test_builder_enables_pdf_images_for_diagrams():
    settings = {"pipeline_defaults": {"mode": "lite"}, "search_provider": "none"}
    builder = PipelineBuilder(settings=settings)
    proposal = builder.build(
        "extract pdf diagrams",
        sources=["/tmp/example.pdf"],
        search_terms=[],
    )
    plan = proposal.recommended
    assert plan.features["transcribe"]
    assert plan.features["ocr_pdf"]
    assert plan.features["pdf_images"]
    assert "--pipeline-transcribe-pdf-images" in plan.args


def test_builder_enables_search_with_searx():
    settings = {
        "pipeline_defaults": {"mode": "lite"},
        "search_provider": "searxng",
        "searx_url": "http://localhost:8080",
    }
    builder = PipelineBuilder(settings=settings)
    proposal = builder.build(
        "harvest and teach jetson",
        sources=[],
        search_terms=["Jetson Orin Nano"],
    )
    plan = proposal.recommended
    assert plan.features["search"]
    assert "--pipeline-search-provider" in plan.args
    assert "searxng" in plan.args
    assert "--searx-url" in plan.args


def test_builder_prefers_full_for_training():
    settings = {"pipeline_defaults": {"mode": "lite"}}
    builder = PipelineBuilder(settings=settings)
    proposal = builder.build("train llm on data", sources=["data/"], search_terms=[])
    assert proposal.recommended.mode == "full"


def test_builder_template_pdf_diagrams_sets_features():
    settings = {"pipeline_defaults": {"mode": "full"}}
    builder = PipelineBuilder(settings=settings)
    proposal = builder.build("", sources=[], search_terms=[], template="pdf-diagrams")
    plan = proposal.recommended
    assert plan.mode == "lite"
    assert plan.features["transcribe"]
    assert plan.features["ocr_pdf"]
    assert plan.features["pdf_images"]


def test_builder_template_harvest_curate_teach_sets_flags():
    settings = {"pipeline_defaults": {"mode": "lite"}, "search_provider": "searxng"}
    builder = PipelineBuilder(settings=settings)
    proposal = builder.build("", sources=[], search_terms=["Jetson"], template="harvest-curate-teach")
    plan = proposal.recommended
    assert plan.mode == "full"
    assert plan.features["search"]
    assert plan.features["download"]
    assert plan.features["teach"]
    assert plan.features["quality"]


def test_builder_template_jetson_preflight_sets_steps_and_source():
    settings = {"pipeline_defaults": {"mode": "full"}}
    builder = PipelineBuilder(settings=settings)
    proposal = builder.build("", sources=[], search_terms=[], template="jetson-deploy-preflight")
    plan = proposal.recommended
    assert plan.mode == "lite"
    assert plan.sources == ["example_input"]
    assert "--pipeline-step" in plan.args
    assert "scan" in plan.args
    assert "manifest" in plan.args
