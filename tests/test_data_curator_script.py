from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "test_data_curator.py"


def test_data_curator_script_pass(tmp_path: Path) -> None:
    root = tmp_path / "data_curator"
    root.mkdir()
    (root / "ok.py").write_text("value = 42\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "passed" in result.stdout.lower()


def test_data_curator_script_fail(tmp_path: Path) -> None:
    root = tmp_path / "data_curator"
    root.mkdir()
    (root / "bad.py").write_text("def broken(:\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "failed" in result.stdout.lower()


def test_data_curator_script_skips_nested_virtualenvs(tmp_path: Path) -> None:
    root = tmp_path / "data_curator"
    root.mkdir()
    (root / "ok.py").write_text("value = 42\n", encoding="utf-8")
    nested = root / "venv" / "lib" / "python3.10" / "site-packages"
    nested.mkdir(parents=True)
    (nested / "foreign_bad.py").write_text("def broken(:\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "total=1" in result.stdout
