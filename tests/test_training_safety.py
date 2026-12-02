from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _write_rows(path: Path, *rows: dict) -> None:
    path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )


def test_stub_trainer_refuses_review_rows_before_creating_output(tmp_path: Path) -> None:
    dataset = tmp_path / "review.jsonl"
    output = tmp_path / "model"
    _write_rows(dataset, {"id": "review", "text": "pending", "quality_status": "review"})

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "train_stub.py"),
            "--dataset",
            str(dataset),
            "--output-dir",
            str(output),
        ],
        text=True,
        capture_output=True,
    )

    assert result.returncode == 2
    assert not (output / "train_stub.json").exists()


def test_nemo_stub_refuses_review_provenance(tmp_path: Path) -> None:
    dataset = tmp_path / "review.jsonl"
    output = tmp_path / "model"
    _write_rows(
        dataset,
        {
            "id": "accepted-looking",
            "text": "pending provenance",
            "quality_status": "accepted",
            "provenance_status": "review",
        },
    )

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "train_nemo_stub.py"),
            "--dataset",
            str(dataset),
            "--output-dir",
            str(output),
        ],
        text=True,
        capture_output=True,
    )

    assert result.returncode == 2
    assert not (output / "train_nemo_stub.json").exists()


def test_wrapper_include_review_flag_remains_fail_closed(tmp_path: Path) -> None:
    dataset = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    _write_rows(
        dataset,
        {"id": "accepted", "text": "A valid accepted teaching unit.", "quality_status": "accepted"},
        {"id": "review", "text": "Needs human review.", "quality_status": "review"},
    )

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "custom-llm-lab" / "data_curator" / "wrap_for_mistral_instruct.py"),
            "--input",
            str(dataset),
            "--output",
            str(output),
            "--include-review",
        ],
        text=True,
        capture_output=True,
    )

    assert result.returncode == 0
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in rows] == ["accepted"]
