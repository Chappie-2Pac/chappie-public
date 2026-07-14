from __future__ import annotations

from chappie_core.pipeline_builder import PipelinePlan
from chappie_core.pipeline_preflight import PipelinePreflight


def _base_features() -> dict:
    return {
        "search": False,
        "download": False,
        "transcribe": False,
        "ocr_pdf": False,
        "pdf_images": False,
        "teach": False,
        "quality": False,
        "evaluate": False,
    }


def test_preflight_reports_missing_transcribe_backend():
    features = _base_features()
    features["transcribe"] = True
    plan = PipelinePlan(
        name="test",
        task="transcribe",
        mode="lite",
        args=[],
        features=features,
    )
    preflight = PipelinePreflight(
        settings={"pipeline_defaults": {"transcribe_engine": "auto", "transcribe_device": "cuda"}},
        tool_checker=lambda _: True,
        module_checker=lambda _: False,
        gpu_checker=lambda: True,
    )
    report = preflight.run(plan)
    assert any(item.key == "transcribe.backend" and item.status == "error" for item in report.findings)


def test_preflight_reports_missing_search_provider():
    features = _base_features()
    features["search"] = True
    plan = PipelinePlan(
        name="test",
        task="search",
        mode="lite",
        args=[],
        features=features,
        search_provider="none",
    )
    preflight = PipelinePreflight(
        settings={},
        tool_checker=lambda _: True,
        module_checker=lambda _: True,
        gpu_checker=lambda: True,
    )
    report = preflight.run(plan)
    assert any(item.key == "search.provider" and item.status == "error" for item in report.findings)
