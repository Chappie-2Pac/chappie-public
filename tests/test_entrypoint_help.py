from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scripts import diagnostics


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


def test_diagnostics_json_returns_failure_for_core_error(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        diagnostics,
        "collect_diagnostics",
        lambda: {"core": {"error": "core unavailable"}},
    )

    assert diagnostics.main(["--json"]) == 1
    assert "core unavailable" in capsys.readouterr().out
