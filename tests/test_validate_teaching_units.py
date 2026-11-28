import json
import subprocess
import sys
from pathlib import Path


def test_validator_reports_truncation_marker_and_missing_fields(tmp_path):
    source = tmp_path / "units.jsonl"
    source.write_text(
        json.dumps(
            {
                "id": "one",
                "instruction": "Extract facts.",
                "input": "A sentence...",
                "output": "A fact.",
            },
            ensure_ascii=False,
        )
        + "\n"
        + json.dumps({"id": "two", "input": "Only input."})
        + "\n",
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "validate_teaching_units.py"),
            "--input",
            str(source),
            "--report",
            str(report_path),
        ],
        check=True,
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "review"
    assert report["counts"]["trailing_cut_markers"] == 1
    assert report["counts"]["missing_required_fields"] == 1


def test_validator_detects_incomplete_chunk_groups(tmp_path):
    source = tmp_path / "units.jsonl"
    records = [
        {
            "id": "one",
            "instruction": "Extract facts.",
            "input": "First.",
            "output": "- First.",
            "source": "source.md",
            "section": "Section",
            "chunk_index": 1,
            "chunk_total": 3,
            "input_boundary_safe": True,
        },
        {
            "id": "three",
            "instruction": "Extract facts.",
            "input": "Third.",
            "output": "- Third.",
            "source": "source.md",
            "section": "Section",
            "chunk_index": 3,
            "chunk_total": 3,
            "input_boundary_safe": True,
        },
    ]
    source.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
    report_path = tmp_path / "report.json"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "validate_teaching_units.py"),
            "--input",
            str(source),
            "--report",
            str(report_path),
        ],
        check=True,
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "review"
    assert report["counts"]["incomplete_chunk_groups"] == 1
    assert report["incomplete_chunk_groups"][0]["missing_indices"] == [2]


def test_validator_reports_source_fidelity_without_deleting_units(tmp_path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source = source_root / "lesson.txt"
    source.write_text("Python uses indentation to define blocks and scopes.", encoding="utf-8")
    units = tmp_path / "units.jsonl"
    units.write_text(
        json.dumps(
            {
                "id": "faithful",
                "instruction": "Extract facts.",
                "input": "Python uses indentation to define blocks.",
                "output": "Indentation defines blocks.",
                "source_path": "lesson.txt",
            }
        )
        + "\n"
        + json.dumps(
            {
                "id": "review",
                "instruction": "Extract facts.",
                "input": "The moon is made of cheese.",
                "output": "The moon is made of cheese.",
                "source_path": "lesson.txt",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"
    subprocess.run(
        [
            sys.executable,
            "scripts/validate_teaching_units.py",
            "--input",
            str(units),
            "--report",
            str(report_path),
            "--source-root",
            str(source_root),
        ],
        check=True,
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["counts"]["review_source_overlap"] == 1
    assert report["counts"]["review_unsubstantiated"] == 1
    assert report["source_fidelity_reviews"][0]["id"] == "review"
