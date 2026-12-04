import json
import subprocess
import sys


def test_quality_gate_marks_near_duplicates_without_dropping_them(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {"id": "a", "text": "python functions accept arguments and return values", "source_path": "a"},
        {"id": "b", "text": "python functions accept arguments and return useful values", "source_path": "b"},
        {"id": "c", "text": "completely unrelated database indexing strategy", "source_path": "c"},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input",
            str(source),
            "--output",
            str(output),
            "--report",
            str(report),
            "--min-chars",
            "1",
            "--near-duplicate-threshold",
            "0.8",
        ],
        check=True,
    )
    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert len(kept) == 3
    assert "review_near_duplicate" in kept[0]["quality_flags"]
    assert "review_near_duplicate" in kept[1]["quality_flags"]
    assert summary["near_duplicate_pairs"] == 1


def test_quality_gate_does_not_flag_adjacent_overlap_chunks(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    shared = "A source passage about embeddings and vector representations. "
    rows = [
        {"id": "one", "type": "text_chunk", "text": shared + "First continuation.", "source_path": "lesson.txt", "chunk_index": 1},
        {"id": "two", "type": "text_chunk", "text": shared + "Second continuation.", "source_path": "lesson.txt", "chunk_index": 2},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
            "--near-duplicate-threshold", "0.5",
        ],
        check=True,
    )
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert summary["near_duplicate_pairs"] == 0
