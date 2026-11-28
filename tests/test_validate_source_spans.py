import json
import subprocess
import sys


def test_validate_source_spans_accepts_repaired_source(tmp_path):
    source = tmp_path / "lesson.txt"
    source.write_text("First sentence.\n\nSecond sentence.", encoding="utf-8")
    dataset = tmp_path / "units.jsonl"
    dataset.write_text(
        "\n".join(
            json.dumps(
                {
                    "repair_status": "source_rechunked",
                    "source_path": str(source),
                    "source_sha256": __import__("hashlib").sha256(source.read_bytes()).hexdigest(),
                    "chunk_index": index,
                    "chunk_total": 2,
                    "char_start": start,
                    "char_end": end,
                    "text": source.read_text()[start:end],
                }
            )
            for index, start, end in ((1, 0, 15), (2, 15, len(source.read_text())))
        )
        + "\n",
        encoding="utf-8",
    )
    report = tmp_path / "report.json"
    subprocess.run([sys.executable, "scripts/validate_source_spans.py", "--input", str(dataset), "--report", str(report)], check=True)
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "ok"
