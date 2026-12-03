import json
import subprocess
import sys
from pathlib import Path

from scripts.validate_teaching_units import validate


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


def test_validator_does_not_call_source_ellipsis_a_cut_for_safe_builder_units(tmp_path):
    source = tmp_path / "units.jsonl"
    source.write_text(
        json.dumps(
            {
                "id": "builder",
                "instruction": "Extract facts.",
                "input": "A source passage ends with an intentional ellipsis...",
                "output": "- A source passage ends with an intentional ellipsis...",
                "input_boundary_safe": True,
                "output_boundary_safe": True,
                "output_truncated": False,
            }
        ) + "\n",
        encoding="utf-8",
    )
    report = validate(source)
    assert report["counts"].get("trailing_cut_markers", 0) == 0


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


def test_validator_detects_duplicate_chunk_indices_and_bad_parent_coordinates(tmp_path):
    source = tmp_path / "units.jsonl"
    records = [
        {
            "id": "one",
            "instruction": "Extract facts.",
            "input": "First source passage.",
            "output": "- First source passage.",
            "source": "source.md",
            "section": "Section",
            "chunk_index": 1,
            "chunk_total": 2,
            "source_chunk_index": 3,
            "source_chunk_total": 2,
            "source_chunk_char_start": 90,
            "source_chunk_char_end": 40,
            "input_boundary_safe": True,
        },
        {
            "id": "two",
            "instruction": "Extract facts.",
            "input": "Second source passage.",
            "output": "- Second source passage.",
            "source": "source.md",
            "section": "Section",
            "chunk_index": 1,
            "chunk_total": 2,
            "source_chunk_index": 1,
            "source_chunk_total": 2,
            "input_boundary_safe": True,
        },
    ]
    source.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")

    report = validate(source)

    assert report["status"] == "review"
    assert report["counts"]["duplicate_chunk_groups"] == 1
    assert report["counts"]["invalid_source_chunk_metadata"] == 1
    assert report["parent_metadata_errors"][0]["kind"] == "invalid_source_chunk_metadata"


def test_validator_reports_invalid_utf8_instead_of_replacing_it(tmp_path):
    source = tmp_path / "invalid.jsonl"
    source.write_bytes(b'{"id":"valid","instruction":"Extract","input":"text","output":"fact"}\xff\n')

    report = validate(source)

    assert report["status"] == "review"
    assert report["counts"]["invalid_utf8"] == 1
    assert report["errors"][0]["kind"] == "invalid_utf8"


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


def test_validator_uses_inline_source_excerpt_and_does_not_overclaim_semantics(tmp_path):
    units = tmp_path / "units.jsonl"
    units.write_text(
        json.dumps(
            {
                "id": "unsupported",
                "instruction": "Extract facts.",
                "input": "Python uses indentation to define blocks and scopes.",
                "output": "- Python makes cheese and is always compiled.",
                "source_excerpt": "Python uses indentation to define blocks and scopes.",
                "input_boundary_safe": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "validate_teaching_units.py"),
            "--input", str(units),
            "--report", str(report_path),
        ],
        check=True,
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["counts"]["review_output_grounding"] == 1
    assert report["status"] == "review"
    assert report["semantic_validation"]["performed"] is False
    assert report["semantic_validation"]["lexical_evidence_check"] is True


def test_validator_supports_structured_extractor_schema_without_boundary_false_positive(tmp_path):
    units = tmp_path / "structured.jsonl"
    units.write_text(
        json.dumps(
            {
                "id": "structured-1",
                "type": "Concept",
                "topic": "Python blocks",
                "core_idea": "Indentation defines blocks and scopes in Python.",
                "why_it_matters": "It makes block structure explicit.",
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
            str(Path("scripts") / "validate_teaching_units.py"),
            "--input", str(units),
            "--report", str(report_path),
        ],
        check=True,
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "ok"
    assert report["schema_counts"] == {"structured": 1}
    assert report["counts"].get("missing_required_fields", 0) == 0
    assert report["counts"].get("missing_input_boundary_metadata", 0) == 0


def test_validator_resolves_relocated_absolute_source_by_source_file(tmp_path):
    source_root = tmp_path / "extracted"
    source_root.mkdir()
    source = source_root / "lesson.txt"
    source.write_text("Python uses indentation to define blocks and scopes.", encoding="utf-8")
    units = tmp_path / "relocated.jsonl"
    units.write_text(
        json.dumps(
            {
                "id": "relocated-1",
                "instruction": "Extract facts.",
                "input": "Python uses indentation to define blocks and scopes.",
                "output": "- Python makes cheese and is always compiled.",
                "source_path": "/old-machine/lesson.html",
                "source_file": "lesson.html",
                "input_boundary_safe": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    report_path = tmp_path / "report.json"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "validate_teaching_units.py"),
            "--input", str(units),
            "--report", str(report_path),
            "--source-root", str(source_root),
        ],
        check=True,
    )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["counts"]["review_output_grounding"] == 1
    assert report["counts"].get("review_missing_source", 0) == 0
