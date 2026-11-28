import json
import hashlib
import subprocess
import sys
from pathlib import Path


def test_validate_mistral_dataset_accepts_self_supervised_records(tmp_path):
    source = tmp_path / "dataset.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "u-1",
                "instruction": "Explain the concept.",
                "input": "A useful source concept.",
                "output": "",
                "training_mode": "self_supervised_continuation",
                "source_path": "lesson.txt",
                "source_sha256": "a" * 64,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/validate_mistral_dataset.py",
            "--input",
            str(source),
            "--report",
            str(report),
        ],
        check=True,
    )
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "ok"


def test_validate_mistral_dataset_rejects_review_records(tmp_path):
    source = tmp_path / "dataset.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "review-1",
                "instruction": "Explain the concept.",
                "input": "A source concept.",
                "output": "",
                "training_mode": "self_supervised_continuation",
                "quality_status": "review",
                "source_path": "lesson.txt",
                "source_sha256": "a" * 64,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/validate_mistral_dataset.py",
            "--input",
            str(source),
            "--report",
            str(report),
        ],
        check=False,
    )
    assert result.returncode != 0
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "review"


def test_validate_mistral_dataset_verifies_source_hash(tmp_path):
    source_file = tmp_path / "lesson.txt"
    source_file.write_text("A local source.", encoding="utf-8")
    dataset = tmp_path / "dataset.jsonl"
    report = tmp_path / "report.json"
    dataset.write_text(
        json.dumps(
            {
                "id": "u-1",
                "instruction": "Explain the concept.",
                "input": "A local source.",
                "output": "",
                "training_mode": "self_supervised_continuation",
                "source_path": str(source_file),
                "source_sha256": hashlib.sha256(source_file.read_bytes()).hexdigest(),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/validate_mistral_dataset.py",
            "--input", str(dataset),
            "--report", str(report),
            "--verify-sources",
        ],
        check=True,
    )
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "ok"
