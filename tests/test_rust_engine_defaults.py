from pathlib import Path

import pytest

from scripts import run_chappie
from chappie_core.settings_store import get_pipeline_defaults
from chappie_core.config import ChappieConfig, LLMConfig
from workflows.data_curation_pipeline import PipelineSpec
from workflows import data_curation_pipeline


def test_pipeline_defaults_select_rust_engines():
    args = run_chappie.parse_args(["--mode", "llm-pipeline"])
    run_chappie._apply_pipeline_defaults(args, get_pipeline_defaults({}))

    assert args.pipeline_chunk_engine == "rust"
    assert args.pipeline_dedup_engine == "rust"


def test_operator_curated_full_export_requires_explicit_flag():
    args = run_chappie.parse_args(
        ["--mode", "llm-pipeline", "--pipeline-operator-curated"]
    )

    assert args.pipeline_operator_curated is True


def test_pipeline_python_engine_override_is_preserved():
    args = run_chappie.parse_args(
        [
            "--mode",
            "llm-pipeline",
            "--pipeline-chunk-engine",
            "python",
            "--pipeline-dedup-engine",
            "python",
        ]
    )
    run_chappie._apply_pipeline_defaults(args, get_pipeline_defaults({}))

    assert args.pipeline_chunk_engine == "python"
    assert args.pipeline_dedup_engine == "python"


def test_pipeline_defaults_select_configured_training_model():
    args = run_chappie.parse_args(["--mode", "llm-pipeline"])
    run_chappie._apply_pipeline_defaults(
        args,
        get_pipeline_defaults(
            {"pipeline_defaults": {"train_model_id": "storage/models/Qwen__Qwen2.5-3B-Instruct"}}
        ),
    )

    assert args.pipeline_train_model_id == "storage/models/Qwen__Qwen2.5-3B-Instruct"


def test_stub_training_does_not_inherit_engine_specific_default_args():
    args = run_chappie.parse_args(
        ["--mode", "llm-pipeline", "--pipeline-train-stub"]
    )
    defaults = get_pipeline_defaults(
        {"pipeline_defaults": {"train_args": ["--unsloth-only-flag"]}}
    )

    run_chappie._apply_pipeline_defaults(args, defaults)

    assert args.pipeline_train_arg in (None, [])


def test_lite_defaults_to_stub_even_when_settings_offer_auto_engine():
    args = run_chappie.parse_args(["--mode", "llm-pipeline", "--pipeline-lite"])
    run_chappie._apply_pipeline_defaults(
        args,
        get_pipeline_defaults({"pipeline_defaults": {"train_engine": "auto"}}),
    )

    assert args.pipeline_train_engine == "auto"
    assert args.pipeline_train_arg in (None, [])


def test_explicit_lite_training_engine_is_preserved():
    args = run_chappie.parse_args(
        [
            "--mode",
            "llm-pipeline",
            "--pipeline-lite",
            "--pipeline-train-engine",
            "unsloth",
        ]
    )
    run_chappie._apply_pipeline_defaults(args, get_pipeline_defaults({}))

    assert args._pipeline_train_engine_explicit is True
    assert args.pipeline_train_engine == "unsloth"


def test_auto_batch_stub_does_not_forward_real_training_arguments(
    monkeypatch, tmp_path
):
    args = run_chappie.parse_args(["--mode", "llm-pipeline"])
    args.pipeline_auto_batch_inbox_root = str(tmp_path / "auto-batches")
    args.pipeline_train_model_id = "storage/models/not-installed"
    args.pipeline_train_arg = ["--curriculum-mode=topic-difficulty"]
    args.pipeline_train_real = False
    args.pipeline_train_stub = False
    args.pipeline_train_script = None
    captured = {}

    monkeypatch.setattr(
        run_chappie.subprocess,
        "run",
        lambda command, check: captured.update(command=command, check=check),
    )

    run_chappie._run_auto_batch_curation(
        args,
        [tmp_path],
        config_path=None,
        plan={
            "batch_size": 1,
            "max_bytes": 1,
            "batches": 1,
            "total_files": 1,
            "total_bytes": 1,
            "total_gb": 0.0,
            "largest_file": 1,
        },
        run_id_prefix="auto-batch-test",
        rkc_enabled=False,
        language="en",
    )

    command = captured["command"]
    assert captured["check"] is True
    assert "--train-stub" in command
    assert "--train-model-id" in command
    assert not any(item.startswith("--train-arg") for item in command)


def test_cli_parse_args_also_accepts_program_name():
    args = run_chappie.parse_args(["run_chappie.py", "--mode", "memory-stats"])
    assert args.mode == "memory-stats"


def test_pipeline_spec_defaults_are_rust():
    spec = PipelineSpec(task="default-test")

    assert spec.chunk_engine == "rust"
    assert spec.dedup_engine == "rust"


def test_pipeline_keeps_rust_chunking_without_tokenizer(tmp_path, monkeypatch):
    engine = tmp_path / "chappie_chunk_engine"
    engine.write_bytes(b"placeholder")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    extracted = workspace / "extracted_text.jsonl"
    extracted.write_text('{"text":"rust fallback"}\n', encoding="utf-8")
    spec = PipelineSpec(
        task="rust-without-tokenizer",
        workspace_root=workspace,
        curator_root=Path("custom-llm-lab/data_curator"),
        chunk_engine="rust",
        chunk_engine_bin=engine,
        chunk_tokenizer_json=None,
    )
    pipeline = data_curation_pipeline.DataCurationPipeline(spec)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    extracted = pipeline.workspace / "extracted_text.jsonl"
    extracted.write_text('{"text":"rust fallback"}\n', encoding="utf-8")
    pipeline.outputs["extracted_text"] = str(extracted)
    captured = {}
    monkeypatch.setattr(
        pipeline,
        "_run_script",
        lambda script, **kwargs: captured.update(script=script, **kwargs),
    )

    pipeline.step_chunk()

    assert captured["extra_args"][captured["extra_args"].index("--engine") + 1] == "rust"
    assert "chunk_engine_fallback" not in pipeline.stats


def test_pipeline_resolves_relative_curator_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    spec = PipelineSpec(
        task="relative-root",
        curator_root=Path("curator"),
        workspace_root=tmp_path / "workspace",
    )

    pipeline = data_curation_pipeline.DataCurationPipeline(spec)

    assert pipeline.spec.curator_root == (tmp_path / "curator").resolve()


def test_lite_pipeline_explains_external_stop_step(tmp_path):
    pipeline = data_curation_pipeline.DataCurationPipeline(
        PipelineSpec(task="lite-stop", workspace_root=tmp_path, lite_mode=True, stop_after="chunk")
    )

    with pytest.raises(ValueError, match="disabled in lite mode"):
        pipeline._resolve_steps()


def test_lite_pipeline_rejects_explicit_external_steps(tmp_path):
    pipeline = data_curation_pipeline.DataCurationPipeline(
        PipelineSpec(
            task="lite-explicit-external",
            workspace_root=tmp_path,
            lite_mode=True,
            steps=["scan", "extract"],
        )
    )

    with pytest.raises(ValueError, match="Explicit pipeline steps"):
        pipeline._resolve_steps()


def test_missing_rust_binary_builds_offline(monkeypatch, tmp_path):
    crate_dir = tmp_path / "crate"
    crate_dir.mkdir()
    calls = []

    monkeypatch.setattr(data_curation_pipeline, "resolve_tool", lambda _name: "/usr/bin/cargo")

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))

    monkeypatch.setattr(data_curation_pipeline.subprocess, "run", fake_run)

    pipeline = object.__new__(data_curation_pipeline.DataCurationPipeline)
    result = pipeline._ensure_rust_binary(
        name="chunk",
        crate_dir=crate_dir,
        binary_name="chunk-engine",
    )

    assert result is None
    assert calls[0][0] == ["/usr/bin/cargo", "build", "--release", "--locked", "--offline"]


def test_rust_binary_resolution_honors_cargo_target_dir(monkeypatch, tmp_path):
    target = tmp_path / "cargo-target" / "release"
    target.mkdir(parents=True)
    binary = target / "chunk-engine"
    binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setenv("CARGO_TARGET_DIR", str(target.parent))

    pipeline = object.__new__(data_curation_pipeline.DataCurationPipeline)
    assert pipeline._ensure_rust_binary(
        name="chunk",
        crate_dir=tmp_path / "crate",
        binary_name="chunk-engine",
    ) == binary


def test_find_cargo_uses_configured_cargo_home_when_path_is_missing(monkeypatch, tmp_path):
    cargo_home = tmp_path / "cargo-home"
    cargo = cargo_home / "bin" / "cargo"
    cargo.parent.mkdir(parents=True)
    cargo.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    cargo.chmod(0o755)

    monkeypatch.setenv("CARGO_HOME", str(cargo_home))
    monkeypatch.setattr(data_curation_pipeline.shutil, "which", lambda _name: None)

    assert data_curation_pipeline.DataCurationPipeline._find_cargo() == str(cargo)


def test_stale_tokenizer_path_reuses_local_model_tokenizer(tmp_path: Path):
    model_dir = tmp_path / "local-model"
    model_dir.mkdir()
    tokenizer = model_dir / "tokenizer.json"
    tokenizer.write_text("{}", encoding="utf-8")
    config = ChappieConfig(
        llm=LLMConfig(provider="transformers", model_id=str(model_dir))
    )
    stale_path = str(tmp_path / "old-machine" / "tokenizer.json")

    resolved = run_chappie._resolve_local_tokenizer_for_config(
        config,
        stale_path,
        explicit=False,
    )

    assert resolved == tokenizer
    assert (
        run_chappie._resolve_local_tokenizer_for_config(
            config,
            stale_path,
            explicit=True,
        )
        is None
    )
