import json
import subprocess
import sys
from pathlib import Path


def test_quality_loop_runner_small_mode_is_repeatable(tmp_path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source_text = "A useful source paragraph with enough content for validation. " * 12
    (source_root / "lesson.txt").write_text(source_text, encoding="utf-8")
    input_path = tmp_path / "input.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "id": "chunk-1",
                "type": "text_chunk",
                "topic": "lesson.txt",
                "text": source_text,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output_dir = tmp_path / "loop"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "run_quality_loop.py"),
            "--input",
            str(input_path),
            "--source-root",
            str(source_root),
            "--output-dir",
            str(output_dir),
            "--mode",
            "small",
            "--sample-size",
            "1",
            "--iterations",
            "2",
        ],
        check=True,
    )

    report = json.loads((output_dir / "loop-report.json").read_text(encoding="utf-8"))
    assert report["mode"] == "small"
    assert len(report["results"]) == 2
    assert all(result["idempotent"] for result in report["results"])
