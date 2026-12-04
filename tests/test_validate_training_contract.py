import json
import subprocess
import sys
from pathlib import Path


def test_training_contract_matches_both_local_trainers(tmp_path):
    dataset = tmp_path / "dataset.jsonl"
    report = tmp_path / "report.json"
    dataset.write_text(
        json.dumps(
            {
                "id": "u-1",
                "instruction": "Explain the concept.",
                "input": "A useful source concept.",
                "output": "",
                "training_mode": "self_supervised_continuation",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/validate_training_contract.py",
            "--input", str(dataset),
            "--report", str(report),
        ],
        check=True,
    )
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["status"] == "ok"
    assert result["counts"]["records"] == 1
    assert result["counts"]["formatted_train_transformers"] == 1
    assert result["counts"]["formatted_train_unsloth"] == 1


def test_training_contract_rejects_nonempty_output(tmp_path):
    dataset = tmp_path / "dataset.jsonl"
    report = tmp_path / "report.json"
    dataset.write_text(
        json.dumps(
            {
                "id": "u-1",
                "instruction": "Explain.",
                "input": "Concept.",
                "output": "Answer.",
                "training_mode": "self_supervised_continuation",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "scripts/validate_training_contract.py", "--input", str(dataset), "--report", str(report)],
        check=False,
    )
    assert result.returncode != 0
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "review"
