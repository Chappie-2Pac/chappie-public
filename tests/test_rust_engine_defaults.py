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


def test_cli_parse_args_also_accepts_program_name():
    args = run_chappie.parse_args(["run_chappie.py", "--mode", "memory-stats"])
    assert args.mode == "memory-stats"


def test_pipeline_spec_defaults_are_rust():
    spec = PipelineSpec(task="default-test")

    assert spec.chunk_engine == "rust"
    assert spec.dedup_engine == "rust"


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


def test_missing_rust_binary_builds_offline(monkeypatch, tmp_path):
    crate_dir = tmp_path / "crate"
    crate_dir.mkdir()
    calls = []

    monkeypatch.setattr(data_curation_pipeline.shutil, "which", lambda name: "/usr/bin/cargo")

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
    assert calls[0][0] == ["/usr/bin/cargo", "build", "--release", "--offline"]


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
