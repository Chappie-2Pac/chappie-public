from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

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
