import json
import subprocess
import sys
from pathlib import Path


def test_quality_gate_marks_review_cases_and_rejects_only_empty(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "quality.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {"id": "short", "text": "tiny", "source_path": "lesson.txt"},
        {"id": "dup-a", "text": "A useful repeated source passage.", "source_path": "lesson.txt"},
        {"id": "dup-b", "text": "A useful repeated source passage.", "source_path": "lesson.txt"},
        {"id": "empty", "text": "", "source_path": "lesson.txt"},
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
            "10",
        ],
        check=True,
    )

    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert {row["id"] for row in kept} == {"short", "dup-a", "dup-b"}
    assert "review_short" in next(row for row in kept if row["id"] == "short")["quality_flags"]
    assert all("review_duplicate" in row["quality_flags"] for row in kept if row["id"].startswith("dup"))
    assert summary["rejected_empty"] == 1
    assert summary["rejected"] == 1
    assert summary["review"] == 3
    assert summary["dropped_duplicate"] == 0


def test_quality_gate_rejects_invalid_utf8_jsonl_instead_of_shifting_records(tmp_path):
    source = tmp_path / "invalid.jsonl"
    output = tmp_path / "quality.jsonl"
    report = tmp_path / "report.json"
    source.write_bytes(b'{"id":"valid","text":"valid source"}\xff\n')

    result = subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert not output.exists()
    assert not report.exists()


def test_quality_gate_keyword_filter_excludes_misses_and_reviews_missing_metadata(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "quality.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {
            "id": "match",
            "text": "Rust engines provide deterministic chunking.",
            "keywords": ["rust", "chunking"],
        },
        {
            "id": "miss",
            "text": "Python documentation explains a separate topic.",
            "keywords": ["rust"],
        },
        {
            "id": "missing",
            "text": "This unit has no dataset keyword metadata.",
        },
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
            "--keywords-from-dataset",
            "--keyword-min-hits", "1",
        ],
        check=True,
    )

    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert {row["id"] for row in kept} == {"match", "missing"}
    missing = next(row for row in kept if row["id"] == "missing")
    assert missing["quality_status"] == "review"
    assert missing["quality_flags"] == ["review_keyword_missing"]
    assert summary["dropped_keyword"] == 1
    assert summary["keyword_records"] == 2
    assert summary["keyword_missing"] == 1
    assert summary["review"] == 1


def test_quality_gate_routes_negation_and_numeric_conflicts_to_review(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "quality.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {
            "id": "negation",
            "input": "The Rust engine preserves source provenance.",
            "output": "The Rust engine does not preserve source provenance.",
            "input_boundary_safe": True,
        },
        {
            "id": "number",
            "input": "The engine uses 8 worker threads for the run.",
            "output": "The engine uses 9 worker threads for the run.",
            "input_boundary_safe": True,
        },
        {
            "id": "faithful",
            "input": "The engine uses 8 worker threads for the run.",
            "output": "The engine uses 8 worker threads for the run.",
            "input_boundary_safe": True,
        },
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
        ],
        check=True,
    )

    kept = {
        row["id"]: row
        for row in map(json.loads, output.read_text(encoding="utf-8").splitlines())
    }
    assert kept["negation"]["quality_status"] == "review"
    assert "review_negation_mismatch" in kept["negation"]["quality_flags"]
    assert kept["number"]["quality_status"] == "review"
    assert "review_numeric_mismatch" in kept["number"]["quality_flags"]
    assert kept["faithful"]["quality_status"] == "accepted"


def test_quality_gate_separates_curated_provenance_from_chunk_boundaries(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "quality.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {"id": "curated", "type": "curated", "text": "A coherent curated teaching summary."},
        {"id": "chunk", "type": "text_chunk", "text": "A raw chunk without offsets."},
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
        ],
        check=True,
    )

    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    curated = next(row for row in kept if row["id"] == "curated")
    chunk = next(row for row in kept if row["id"] == "chunk")
    assert "review_boundary" not in curated["quality_flags"]
    assert curated["provenance_flags"] == ["review_missing_source"]
    assert "review_missing_chunk_metadata" in chunk["provenance_flags"]
    assert "review_boundary" not in chunk["quality_flags"]


def test_quality_gate_accepts_complete_short_curated_unit_with_info_flag(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "quality.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "short-curated",
                "type": "curated",
                "text": "Topic: Pandas\n\nCore idea: A library for data analysis.\n\nDifficulty level: beginner",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "200",
        ],
        check=True,
    )
    row = json.loads(output.read_text(encoding="utf-8"))
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert row["quality_status"] == "accepted"
    assert "info_short_structured" in row["quality_flags"]
    assert summary["review"] == 0
    assert summary["info_flag_counts"]["info_short_structured"] == 1


def test_quality_gate_reviews_weak_teaching_output_grounding(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {
            "id": "unsupported-output",
            "instruction": "Extract facts.",
            "input": "Python uses indentation to define blocks and scopes.",
            "output": "- Python makes cheese and is always compiled.",
            "source_excerpt": "Python uses indentation to define blocks and scopes.",
            "source_path": "lesson.txt",
            "input_boundary_safe": True,
        },
        {
            "id": "supported-output",
            "instruction": "Extract facts.",
            "input": "Python uses indentation to define blocks and scopes.",
            "output": "- Indentation defines blocks and scopes in Python.",
            "source_excerpt": "Python uses indentation to define blocks and scopes.",
            "source_path": "lesson.txt",
            "input_boundary_safe": True,
        },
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
        ],
        check=True,
    )

    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    unsupported = next(row for row in kept if row["id"] == "unsupported-output")
    supported = next(row for row in kept if row["id"] == "supported-output")
    summary = json.loads(report.read_text(encoding="utf-8"))

    assert unsupported["quality_status"] == "review"
    assert "review_output_grounding" in unsupported["quality_flags"]
    assert unsupported["teaching_unit_evidence"]["support_ratio"] < 0.5
    assert "review_output_grounding" not in supported["quality_flags"]
    assert summary["teaching_unit_evidence_checked"] == 2
    assert summary["teaching_unit_evidence_review"] == 1
    assert summary["semantic_validation"]["performed"] is False


def test_quality_gate_detects_source_corruption_outside_excerpt(tmp_path):
    source_file = tmp_path / "corrupt-source.txt"
    source_file.write_bytes("A clean excerpt.\n".encode("utf-8") + b"\x00" * 32)
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "source-corrupt",
                "instruction": "Extract facts.",
                "input": "A clean excerpt.",
                "output": "- A clean excerpt.",
                "source_path": str(source_file),
                "input_boundary_safe": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )
    row = json.loads(output.read_text(encoding="utf-8"))
    assert row["quality_status"] == "review"
    assert "review_source_encoding" in row["quality_flags"]


def test_quality_gate_accepts_a_leading_source_bom_after_normalization(tmp_path):
    source_file = tmp_path / "bom-source.txt"
    source_file.write_bytes(b"\xef\xbb\xbfA clean source excerpt.\n")
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "source-bom",
                "instruction": "Extract facts.",
                "input": "A clean source excerpt.",
                "output": "- A clean source excerpt.",
                "source_path": str(source_file),
                "input_boundary_safe": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )
    row = json.loads(output.read_text(encoding="utf-8"))
    assert "review_source_encoding" not in row["quality_flags"]


def test_quality_gate_does_not_confuse_language_exercise_with_course_boilerplate(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {
            "id": "exercise",
            "text": "Write a review in German of a concert you attended.",
            "source_path": "lesson.txt",
        },
        {
            "id": "boilerplate",
            "text": "Please leave a review of this course before you finish.",
            "source_path": "lesson.txt",
        },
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
        ],
        check=True,
    )
    rows_by_id = {
        row["id"]: row
        for row in map(json.loads, output.read_text(encoding="utf-8").splitlines())
    }
    assert "review_course_meta" not in rows_by_id["exercise"]["quality_flags"]
    assert "review_course_meta" in rows_by_id["boilerplate"]["quality_flags"]


def test_quality_gate_checks_deterministic_extractive_fidelity(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {
            "id": "complete",
            "instruction": "Extract facts.",
            "input": "Python uses indentation to define blocks and scopes. Python also supports modules.",
            "output": "- Python uses indentation to define blocks and scopes.\n- Python also supports modules.",
            "source_excerpt_sha256": "a" * 64,
            "source_locator": {"kind": "section_char_range"},
            "input_boundary_safe": True,
        },
        {
            "id": "incomplete",
            "instruction": "Extract facts.",
            "input": "Python uses indentation to define blocks and scopes. Python also supports modules and packages.",
            "output": "- Python uses indentation to define blocks and scopes.",
            "source_excerpt_sha256": "b" * 64,
            "source_locator": {"kind": "section_char_range"},
            "input_boundary_safe": True,
        },
        {
            "id": "invented",
            "instruction": "Extract facts.",
            "input": "Python uses indentation to define blocks and scopes.",
            "output": "- Python is always compiled into machine code.",
            "source_excerpt_sha256": "c" * 64,
            "source_locator": {"kind": "section_char_range"},
            "input_boundary_safe": True,
        },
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
        ],
        check=True,
    )

    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    summary = json.loads(report.read_text(encoding="utf-8"))
    complete = next(row for row in kept if row["id"] == "complete")
    incomplete = next(row for row in kept if row["id"] == "incomplete")
    invented = next(row for row in kept if row["id"] == "invented")
    assert complete["quality_status"] == "accepted"
    assert incomplete["quality_status"] == "review"
    assert "review_source_incomplete" in incomplete["quality_flags"]
    assert invented["quality_status"] == "review"
    assert "review_extractive_fidelity" in invented["quality_flags"]
    assert summary["teaching_unit_extractive_checked"] == 3
    assert summary["teaching_unit_extractive_review"] == 2


def test_quality_gate_routes_long_single_bullet_extract_to_review(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    excerpt = (
        "First source paragraph contains a concrete fact and mechanism.\n\n"
        "Second source paragraph contains another concrete fact and a consequence.\n\n"
        "Third source paragraph contains a final fact and a limitation."
    )
    row = {
        "id": "single-bullet",
        "instruction": "Extract facts.",
        "input": excerpt + " " + ("Additional source detail. " * 80),
        "output": "- " + excerpt + " " + ("Additional source detail. " * 80),
        "source_excerpt_sha256": "d" * 64,
        "source_locator": {"kind": "section_char_range"},
        "input_boundary_safe": True,
    }
    source.write_text(json.dumps(row) + "\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )

    result = json.loads(output.read_text(encoding="utf-8"))
    evidence = result["teaching_unit_extractive_evidence"]
    assert result["quality_status"] == "review"
    assert "review_bullet_structure" in result["quality_flags"]
    assert evidence["output_bullet_count"] == 1
    assert evidence["source_paragraph_count"] >= 3


def test_quality_gate_routes_dropped_numeric_source_marker_to_review(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    row = {
        "id": "marker-loss",
        "instruction": "Extract facts.",
        "input": (
            "0. Zero-based item remains identifiable.\n"
            "20. High-index item remains identifiable."
        ),
        "output": (
            "- Zero-based item remains identifiable.\n"
            "- High-index item remains identifiable."
        ),
        "source_excerpt_sha256": "d" * 64,
        "source_locator": {"kind": "section_char_range"},
        "input_boundary_safe": True,
    }
    source.write_text(json.dumps(row) + "\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )

    result = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    evidence = result["teaching_unit_extractive_evidence"]
    assert result["quality_status"] == "review"
    assert "review_source_marker_loss" in result["quality_flags"]
    assert evidence["missing_source_numeric_list_markers"] == ["0.", "20."]


def test_quality_gate_routes_course_marketing_units_to_review(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "marketing",
                "instruction": "Extract facts.",
                "input": "Congratulations on completing this course! Please leave a review.",
                "output": "- Congratulations on completing this course!\n- Please leave a review.",
                "source_excerpt": "Congratulations on completing this course! Please leave a review.",
                "source_path": "lesson.txt",
                "input_boundary_safe": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )

    row = json.loads(output.read_text(encoding="utf-8"))
    assert row["quality_status"] == "review"
    assert "review_course_meta_course_completion_boilerplate" in row["quality_flags"]
    assert "review_course_meta_course_review_request" in row["quality_flags"]


def test_quality_gate_routes_course_resource_and_promotion_units_to_review(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    rows = [
        {
            "id": "resources",
            "instruction": "Extract facts.",
            "input": "Access the resources for this course here: https://drive.google.com/drive/folders/demo",
            "output": "- Access the resources for this course here: https://drive.google.com/drive/folders/demo",
            "source_path": "lesson.txt",
            "input_boundary_safe": True,
        },
        {
            "id": "community",
            "instruction": "Extract facts.",
            "input": "Click here to join the private and exclusive Online Discord Community.",
            "output": "- Click here to join the private and exclusive Online Discord Community.",
            "source_path": "lesson.txt",
            "input_boundary_safe": True,
        },
        {
            "id": "channel",
            "instruction": "Extract facts.",
            "input": "And do not forget to subscribe to my Channel for tutorials.",
            "output": "- And do not forget to subscribe to my Channel for tutorials.",
            "source_path": "lesson.txt",
            "input_boundary_safe": True,
        },
        {
            "id": "future",
            "instruction": "Extract facts.",
            "input": "These updates will be ready by July 7th.",
            "output": "- These updates will be ready by July 7th.",
            "source_path": "lesson.txt",
            "input_boundary_safe": True,
        },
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
        ],
        check=True,
    )

    output_rows = {
        row["id"]: row
        for row in map(json.loads, output.read_text(encoding="utf-8").splitlines())
    }
    for row in output_rows.values():
        assert row["quality_status"] == "review"
        assert "review_course_meta" in row["quality_flags"]
