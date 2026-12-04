import json
import subprocess
import sys


def test_quality_loops_run_all_scopes_without_input_mutation(tmp_path):
    source = tmp_path / "units.jsonl"
    rows = [{"id": f"u-{i}", "text": ("Useful source sentence. " * (i + 1)), "source_path": "lesson.txt"} for i in range(120)]
    original = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    source.write_text(original, encoding="utf-8")
    output_dir = tmp_path / "loops"
    result = subprocess.run(
        [sys.executable, "scripts/quality_loops.py", "--input", str(source), "--output-dir", str(output_dir), "--max-chars", "256"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((output_dir / "quality-loops-report.json").read_text(encoding="utf-8"))
    assert len(report["loops"]) == 12
    assert report["status"] == "ok"
    assert source.read_text(encoding="utf-8") == original
    assert all(loop["independent_check"]["max_chars_respected"] for loop in report["loops"])
