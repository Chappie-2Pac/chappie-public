import json
import subprocess
import sys


def test_source_file_loops_isolate_groups_and_preserve_input(tmp_path):
    source = tmp_path / "units.jsonl"
    rows = [
        {"id": "a1", "text": "Alpha source fact. " * 4, "source_path": "alpha.txt"},
        {"id": "a2", "text": "Another alpha fact.", "source_path": "alpha.txt"},
        {"id": "b1", "text": "Beta source fact.", "source_path": "beta.txt"},
    ]
    original = "\n".join(json.dumps(row) for row in rows) + "\n"
    source.write_text(original, encoding="utf-8")
    output_dir = tmp_path / "file-loops"
    result = subprocess.run(
        [sys.executable, "scripts/quality_file_loops.py", "--input", str(source), "--output-dir", str(output_dir), "--max-chars", "256"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((output_dir / "source-quality-report.json").read_text(encoding="utf-8"))
    assert report["source_groups_total"] == 2
    assert report["source_groups_processed"] == 2
    assert report["source_groups_promotable"] == 2
    assert source.read_text(encoding="utf-8") == original
