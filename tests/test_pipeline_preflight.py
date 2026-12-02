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


def test_preflight_default_tool_checker_uses_local_resolution(monkeypatch):
    preflight = PipelinePreflight(settings={})
    monkeypatch.setattr(
        "chappie_core.pipeline_preflight.resolve_tool",
        lambda _name: "/project/.venv/bin/llama-cli",
    )

    assert preflight._default_tool_checker("llama-cli") is True


def test_preflight_uses_configured_local_training_model_when_flag_is_omitted(tmp_path):
    model_dir = tmp_path / "Qwen"
    model_dir.mkdir()
    plan = PipelinePlan(
        name="real-training",
        task="train",
        mode="full",
        args=["--pipeline-train-real"],
        features=_base_features(),
    )
    preflight = PipelinePreflight(
        settings={"pipeline_defaults": {"train_model_id": str(model_dir)}},
        tool_checker=lambda _: True,
        module_checker=lambda _: True,
        gpu_checker=lambda: True,
    )

    report = preflight.run(plan)

    assert not any(
        item.key == "train.model_source" and item.status == "error"
        for item in report.findings
    )
