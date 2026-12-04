from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import bootstrap_chappie, diagnostics
from scripts import run_chappie


ROOT = Path(__file__).resolve().parents[1]


def test_diagnostics_help_is_real_help() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/diagnostics.py", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "usage:" in result.stdout.lower()
    assert "diagnostic" in result.stdout.lower()


def test_continue_help_does_not_attempt_resume() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/run_chappie_continue.py", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "usage:" in result.stdout.lower()
    assert "resume" in result.stdout.lower()


def test_bootstrap_skip_pip_still_creates_virtualenv(tmp_path: Path) -> None:
    venv_path = tmp_path / "venv"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/bootstrap_chappie.py",
            "--skip-system",
            "--skip-pip",
            "--skip-rust",
            "--pip-extra",
            "llm",
            "--venv",
            str(venv_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    python_path = (
        venv_path / "Scripts" / "python.exe"
        if os.name == "nt"
        else venv_path / "bin" / "python"
    )
    assert python_path.exists()
    assert "virtual environment ready" in result.stdout.lower()


def test_bootstrap_resolves_relative_venv_from_caller(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "bootstrap_chappie.py"),
            "--skip-system",
            "--skip-pip",
            "--skip-rust",
            "--venv",
            "relative-venv",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    python_path = (
        tmp_path / "relative-venv" / "Scripts" / "python.exe"
        if os.name == "nt"
        else tmp_path / "relative-venv" / "bin" / "python"
    )
    assert python_path.exists()


def test_bootstrap_parses_pip_args_that_start_with_dashes() -> None:
    args = bootstrap_chappie.parse_args(
        ["--skip-system", "--pip-args", "--no-deps --no-cache-dir"]
    )

    assert args.skip_system is True
    assert args.pip_args == "--no-deps --no-cache-dir"


def test_bootstrap_rejects_malformed_pip_args_before_running() -> None:
    with pytest.raises(SystemExit):
        bootstrap_chappie.parse_args(["--pip-args", '"unterminated'])


def test_bootstrap_does_not_consume_following_bootstrap_option_as_pip_value() -> None:
    with pytest.raises(SystemExit):
        bootstrap_chappie.parse_args(["--pip-args", "--skip-rust"])


def test_bootstrap_parses_optional_project_extras() -> None:
    args = bootstrap_chappie.parse_args(
        ["--skip-system", "--skip-rust", "--pip-extra", "llama"]
    )

    assert args.pip_extra == ["llama"]
    assert args.skip_rust is True


def test_bootstrap_prefers_project_rust_tools_before_system_path(monkeypatch, tmp_path: Path) -> None:
    project = tmp_path / "project"
    cargo = project / ".venv" / "bin" / "cargo"
    cargo.parent.mkdir(parents=True)
    cargo.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    cargo.chmod(0o755)
    monkeypatch.setattr(bootstrap_chappie, "ROOT", project)
    monkeypatch.setattr(bootstrap_chappie.shutil, "which", lambda _name: "/usr/bin/cargo")

    assert bootstrap_chappie._resolve_tool("cargo", tmp_path / "new-venv") == str(cargo)


def test_bootstrap_disables_pip_cache_by_default_but_respects_explicit_policy() -> None:
    assert bootstrap_chappie._normalize_pip_args("") == ["--no-cache-dir"]
    assert bootstrap_chappie._normalize_pip_args("--no-deps") == [
        "--no-cache-dir",
        "--no-deps",
    ]
    assert bootstrap_chappie._normalize_pip_args("--cache-dir /tmp/pip-cache") == [
        "--cache-dir",
        "/tmp/pip-cache",
    ]


def test_bootstrap_low_disk_preflight_reports_extra_specific_requirement(tmp_path: Path) -> None:
    usage = lambda _path: SimpleNamespace(free=6 * bootstrap_chappie.GIB)
    error = bootstrap_chappie._free_space_error(
        tmp_path / "venv",
        ["llm", "llama"],
        usage_fn=usage,
    )

    assert error is not None
    assert "10.0 GiB required" in error
    assert "allow-low-disk" not in error


def test_bootstrap_low_disk_preflight_accepts_sufficient_space(tmp_path: Path) -> None:
    usage = lambda _path: SimpleNamespace(free=10 * bootstrap_chappie.GIB)

    assert bootstrap_chappie._free_space_error(
        tmp_path / "venv",
        ["llm"],
        usage_fn=usage,
    ) is None


def test_bootstrap_skipped_pip_does_not_require_extra_disk_budget() -> None:
    assert bootstrap_chappie._required_free_space_bytes([]) == bootstrap_chappie.MIN_FREE_SPACE_BYTES


def test_pipeline_quality_fallback_is_explicit() -> None:
    args = run_chappie.parse_args(
        [
            "--mode",
            "llm-pipeline",
            "--pipeline-teach-quality-allow-fallback",
        ]
    )

    assert args.pipeline_teach_quality_allow_fallback is True


def test_legacy_ollama_teach_extractor_is_not_a_supported_cli_option() -> None:
    with pytest.raises(SystemExit):
        run_chappie.parse_args(
            [
                "--mode",
                "llm-pipeline",
                "--pipeline-external-teach-extractor",
            ]
        )


def test_non_interactive_start_skips_jetson_prompt() -> None:
    config = object()
    args = SimpleNamespace(profile=None, non_interactive=True)

    assert run_chappie._maybe_apply_jetson_profile(args, config) is config


def test_pipeline_full_and_lite_are_mutually_exclusive() -> None:
    with pytest.raises(SystemExit):
        run_chappie.parse_args(
            ["--mode", "llm-pipeline", "--pipeline-full", "--pipeline-lite"]
        )


def test_mode_rejects_pipeline_options_in_workflow_mode() -> None:
    with pytest.raises(SystemExit):
        run_chappie.parse_args(
            ["--mode", "workflow", "--pipeline-full", "--workflow-validate-only"]
        )


def test_teach_llm_quantization_defaults_to_llm_config() -> None:
    args = run_chappie.parse_args(["--mode", "llm-pipeline", "--pipeline-teach-llm"])

    assert args.pipeline_teach_llm_quantization is None


def test_teaching_gold_is_a_pipeline_evaluation_request() -> None:
    args = run_chappie.parse_args(
        [
            "--mode",
            "llm-pipeline",
            "--pipeline-teaching-gold",
            "quality_fixtures/teaching_gold.example.json",
        ]
    )

    assert args.pipeline_teaching_gold.endswith("teaching_gold.example.json")


def test_venv_root_extraction_accepts_exported_posix_assignment() -> None:
    roots = bootstrap_chappie._extract_venv_roots(
        b"export VIRTUAL_ENV=/old/project/.venv\n"
    )

    assert "/old/project/.venv" in roots


@pytest.mark.skipif(os.name == "nt", reason="POSIX launcher repair is tested on Linux")
def test_bootstrap_repairs_relocated_virtualenv(tmp_path: Path) -> None:
    venv_path = tmp_path / "venv"
    create = subprocess.run(
        [sys.executable, "-m", "venv", str(venv_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert create.returncode == 0

    activate = venv_path / "bin" / "activate"
    activate.write_text(
        activate.read_text(encoding="utf-8").replace(str(venv_path), "/old/project/.venv"),
        encoding="utf-8",
    )
    user_file = venv_path / "bin" / "user-note"
    user_content = "ordinary file containing /old/project/.venv\n"
    user_file.write_text(user_content, encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "scripts/bootstrap_chappie.py",
            "--skip-system",
            "--skip-pip",
            "--skip-rust",
            "--venv",
            str(venv_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert str(venv_path) in activate.read_text(encoding="utf-8")
    script_names = [
        "pip",
        "pip3",
        f"pip{sys.version_info.major}.{sys.version_info.minor}",
    ]
    for script_name in script_names:
        script = venv_path / "bin" / script_name
        if not script.exists():
            continue
        assert script.read_text(encoding="utf-8").splitlines()[0].startswith(
            f"#!{venv_path}/bin/python"
        )
    assert user_file.read_text(encoding="utf-8") == user_content


def test_diagnostics_json_returns_failure_for_core_error(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        diagnostics,
        "collect_diagnostics",
        lambda: {"core": {"error": "core unavailable"}},
    )

    assert diagnostics.main(["--json"]) == 1
    assert "core unavailable" in capsys.readouterr().out


def test_llama_capability_requires_adapter_cli(monkeypatch) -> None:
    monkeypatch.setattr(
        diagnostics,
        "resolve_tool",
        lambda name: "/opt/llama/main" if name == "main" else None,
    )

    assert diagnostics._resolve_llama_cli() == "/opt/llama/main"


def test_diagnostics_fails_when_required_rust_engines_are_missing(capsys) -> None:
    report = {
        "core": {
            "config_loaded": True,
            "constraints_loaded": True,
            "lifecycle_ready": True,
            "core_initialized": True,
            "self_description": True,
        },
        "gpu": {},
        "missing": [],
        "required_missing": ["rust_chunk_engine"],
        "tesseract_languages": [],
        "ocr_default_lang": "",
    }

    assert diagnostics.render_diagnostics(report) is False
    assert "rust_chunk_engine" in capsys.readouterr().out


def test_diagnostics_fails_when_configured_transformers_cuda_is_unavailable(capsys) -> None:
    report = {
        "core": {
            "config_loaded": True,
            "constraints_loaded": True,
            "lifecycle_ready": True,
            "core_initialized": True,
            "self_description": True,
        },
        "gpu": {
            "provider_hint": "transformers",
            "cuda_available": False,
            "hardware_visible": True,
        },
        "missing": [],
        "required_missing": [],
        "tesseract_languages": [],
        "ocr_default_lang": "",
    }

    assert diagnostics.render_diagnostics(report) is False
    output = capsys.readouterr().out
    assert "CUDA runtime" in output
    assert "DEGRADED" in output
