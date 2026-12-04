import json
import subprocess
import sys


def test_diversification_adds_type_metadata_without_changing_facts(tmp_path):
    source = tmp_path / "units.jsonl"
    output = tmp_path / "diverse.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {"id": "definition", "input": "A cache is a store of reusable values.", "output": "Definition."},
        {"id": "procedure", "input": "Steps: first install the package, then configure it.", "output": "Procedure."},
        {"id": "debug", "input": "The traceback shows an exception; debug the error.", "output": "Fix it."},
    ]
    original = "\n".join(json.dumps(row) for row in rows) + "\n"
    source.write_text(original, encoding="utf-8")
    subprocess.run(
        [sys.executable, "scripts/diversify_teaching_units.py", "--input", str(source), "--output", str(output), "--report", str(report)],
        check=True,
    )
    result = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert [row["teaching_unit_type"] for row in result] == ["definition", "procedure", "debugging"]
    assert [(row["input"], row["output"]) for row in result] == [(row["input"], row["output"]) for row in rows]
    assert summary["new_facts_added"] == 0
    assert source.read_text(encoding="utf-8") == original
