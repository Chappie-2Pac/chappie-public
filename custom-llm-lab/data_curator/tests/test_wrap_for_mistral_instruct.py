import json
import subprocess
import sys
from pathlib import Path


def test_wrapper_skips_review_and_preserves_provenance(tmp_path):
    repo_root = Path(__file__).resolve().parents[3]
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    rows = [
        {
            "id": "accepted-1",
            "type": "curated",
            "topic": "Example",
            "text": "A useful technical concept with sufficient context for training.",
            "quality_status": "accepted",
            "source_path": "lesson.txt",
            "source_sha256": "a" * 64,
        },
        {
            "id": "review-1",
            "type": "curated",
            "text": "Review this unit before training.",
            "quality_status": "review",
        },
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            str(repo_root / "custom-llm-lab/data_curator/wrap_for_mistral_instruct.py"),
            "--input",
            str(source),
            "--output",
            str(output),
        ],
        check=True,
    )

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    assert records[0]["id"] == "accepted-1"
    assert records[0]["training_mode"] == "self_supervised_continuation"
    assert records[0]["source_sha256"] == "a" * 64
    assert records[0]["output"] == ""
