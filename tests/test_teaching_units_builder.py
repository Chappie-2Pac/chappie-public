import json
import subprocess
import sys
from pathlib import Path


def test_build_teaching_units_from_markdown(tmp_path):
    sample = tmp_path / "sample.md"
    sample.write_text(
        "# Title\n\nThis is the first sentence. This is the second sentence.\n",
        encoding="utf-8",
    )

    output = tmp_path / "teaching_units.jsonl"
    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source",
            str(sample),
            "--output",
            str(output),
            "--min-chars",
            "10",
        ],
        check=True,
    )

    lines = output.read_text(encoding="utf-8").strip().splitlines()
    assert lines
    payload = json.loads(lines[0])
    assert payload["instruction"]
    assert payload["input"]
    assert payload["output"]
