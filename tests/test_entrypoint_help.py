from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts import bootstrap_chappie, diagnostics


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
            "--venv",
            str(venv_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert (venv_path / "bin" / "python").exists()
    assert "virtual environment ready" in result.stdout.lower()


def test_bootstrap_parses_pip_args_that_start_with_dashes() -> None:
    args = bootstrap_chappie.parse_args(
        ["--skip-system", "--pip-args", "--no-deps --no-cache-dir"]
    )

    assert args.skip_system is True
    assert args.pip_args == "--no-deps --no-cache-dir"


def test_diagnostics_json_returns_failure_for_core_error(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        diagnostics,
        "collect_diagnostics",
        lambda: {"core": {"error": "core unavailable"}},
    )

    assert diagnostics.main(["--json"]) == 1
    assert "core unavailable" in capsys.readouterr().out
