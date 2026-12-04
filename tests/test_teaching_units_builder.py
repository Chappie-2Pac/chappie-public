import hashlib
import json
import subprocess
import sys
from pathlib import Path

from scripts.teaching_unit_quality import extractive_source_coverage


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


def test_long_input_uses_readable_boundaries_and_preserves_chunk_metadata(tmp_path):
    sample = tmp_path / "long.md"
    sentences = [f"Sentence number {index} contains useful source facts." for index in range(30)]
    sample.write_text("# Long section\n\n" + " ".join(sentences), encoding="utf-8")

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
            "--max-input-chars",
            "120",
            "--overlap-chars",
            "20",
        ],
        check=True,
    )

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records) > 1
    assert all(len(record["input"]) <= 120 for record in records)
    assert all(record["input_end_boundary_safe"] for record in records)
    assert records[0]["input_start_boundary_safe"] is True
    assert any(record["input_start_boundary_safe"] is False for record in records[1:])
    assert any(record["input_boundary_safe"] is False for record in records[1:])
    assert all(record["chunk_total"] == len(records) for record in records)
    assert all(record["source_path"] == str(sample) for record in records)
    assert all(record["source_file"] == sample.name for record in records)
    assert all(len(record["source_sha256"]) == 64 for record in records)
    assert all(record["char_end"] > record["char_start"] for record in records)
    assert all(not record["input"].endswith(("Sentence", "contains", "useful")) for record in records)


def test_builder_marks_hard_cut_before_punctuation_for_review(tmp_path):
    sample = tmp_path / "hard-cut.txt"
    sample.write_text("x" * 20 + ". The next sentence contains useful facts.", encoding="utf-8")
    output = tmp_path / "teaching_units.jsonl"
    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
            "--min-chars", "1",
            "--max-input-chars", "20",
            "--overlap-chars", "0",
        ],
        check=True,
    )
    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert records
    assert records[0]["input_boundary_safe"] is False


def test_jsonl_builder_preserves_unsafe_parent_boundary_evidence(tmp_path):
    source = tmp_path / "parent.txt"
    content = "The first sentence contains a long source fact. The second sentence is also useful."
    source.write_text(content, encoding="utf-8")
    parent_start = content.index("sentence", 4)
    input_jsonl = tmp_path / "parent.jsonl"
    input_jsonl.write_text(
        json.dumps(
            {
                "text": content[parent_start:],
                "source_path": str(source),
                "source_file": source.name,
                "source_sha256": "a" * 64,
                "source_chunk_char_start": parent_start,
                "source_chunk_char_end": len(content),
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "teaching_units.jsonl"
    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--input-jsonl", str(input_jsonl),
            "--output", str(output),
            "--min-chars", "10",
        ],
        check=True,
    )
    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert records
    assert records[0]["source_chunk_start_boundary_safe"] is False
    assert records[0]["source_chunk_end_boundary_safe"] is True
    assert records[0]["source_chunk_boundary_safe"] is False


def test_skipped_short_windows_do_not_create_phantom_chunk_gaps(tmp_path):
    sample = tmp_path / "short-tail.md"
    sentences = [f"Sentence number {index} contains useful source facts." for index in range(12)]
    sample.write_text("# Short tail\n\n" + " ".join(sentences), encoding="utf-8")

    output = tmp_path / "teaching_units.jsonl"
    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
            "--min-chars", "100",
            "--max-input-chars", "120",
            "--overlap-chars", "0",
        ],
        check=True,
    )

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert records
    assert {record["chunk_index"] for record in records} == set(range(1, len(records) + 1))
    assert {record["chunk_total"] for record in records} == {len(records)}


def test_long_output_is_marked_when_safely_bounded(tmp_path):
    sample = tmp_path / "notes.md"
    bullets = "\n".join(f"- Important fact {index} is retained." for index in range(20))
    sample.write_text("# Notes\n\n" + bullets, encoding="utf-8")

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
            "--max-output-chars",
            "80",
        ],
        check=True,
    )

    record = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    assert len(record["output"]) <= 80
    assert record["output_truncated"] is True
    assert record["output_truncation_reason"] == "max_output_chars"
    assert not record["output"].endswith(("Important", "fact", "is"))


def test_default_window_and_output_budget_keep_normal_long_sources_complete(tmp_path):
    sample = tmp_path / "default-limits.txt"
    sentences = [
        f"The source contains complete fact number {index} with enough detail."
        for index in range(90)
    ]
    sample.write_text("\n\n".join(sentences), encoding="utf-8")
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

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records) > 1
    assert all(len(record["input"]) <= 4000 for record in records)
    assert all(len(record["output"]) <= 6000 for record in records)
    assert all(record["output_truncated"] is False for record in records)


def test_horizontal_rules_do_not_hide_the_rest_of_a_plain_text_source(tmp_path):
    sample = tmp_path / "horizontal-rule.txt"
    sample.write_text(
        "--- Onehack.us e-Learning Platform ---\n\n"
        "Hello everyone. Welcome to prompt engineering.\n\n"
        "The course explains how clear prompts guide language models.",
        encoding="utf-8",
    )
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
            "--min-chars", "10",
        ],
        check=True,
    )

    record = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    assert "Hello everyone." in record["output"]
    assert "clear prompts guide language models." in record["output"]


def test_mixed_prose_and_lists_preserve_source_context(tmp_path):
    sample = tmp_path / "lesson.txt"
    sample.write_text(
        "A running average tracks the central tendency of sensor measurements.\n\n"
        "1. Add the current observation to the running sum\n"
        "   before computing the average.\n"
        "2. Divide by the total count of recorded observations.\n\n"
        "An empty observation set has no defined average.\n",
        encoding="utf-8",
    )
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
        ],
        check=True,
    )

    record = json.loads(output.read_text(encoding="utf-8"))
    assert record["output"].splitlines() == [
        "- A running average tracks the central tendency of sensor measurements.",
        "- 1. Add the current observation to the running sum",
        "   before computing the average.",
        "- 2. Divide by the total count of recorded observations.",
        "- An empty observation set has no defined average.",
    ]
    assert record["output_truncated"] is False
    flags, evidence = extractive_source_coverage(record)
    assert flags == []
    assert evidence["source_coverage_ratio"] == 1.0
    assert evidence["output_line_match_ratio"] == 1.0


def test_builder_preserves_numbered_source_markers(tmp_path):
    sample = tmp_path / "numbered.txt"
    sample.write_text(
        "0. Zero-based item remains identifiable.\n"
        "20. High-index item remains identifiable.\n",
        encoding="utf-8",
    )
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
            "--min-chars", "1",
        ],
        check=True,
    )

    record = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    assert record["output"].splitlines() == [
        "- 0. Zero-based item remains identifiable.",
        "- 20. High-index item remains identifiable.",
    ]


def test_builder_strips_only_a_leading_bom_and_records_normalization(tmp_path):
    sample = tmp_path / "bom.txt"
    sample.write_text("\ufeff" + ("A useful source fact is retained. " * 20), encoding="utf-8")
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
            "--min-chars", "10",
        ],
        check=True,
    )

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert records
    assert all(not record["input"].startswith("\ufeff") for record in records)
    assert all(record["source_normalization_flags"] == ["leading_bom_removed"] for record in records)


def test_builder_quarantines_nul_contaminated_source_with_report(tmp_path):
    sample = tmp_path / "corrupt.txt"
    sample.write_bytes(("A useful source fact is retained. " * 20).encode("utf-8") + b"\x00" * 32)
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(sample),
            "--output", str(output),
            "--min-chars", "10",
        ],
        check=True,
    )

    assert output.read_text(encoding="utf-8") == ""
    report = json.loads((tmp_path / "teaching_units.source-report.json").read_text(encoding="utf-8"))
    assert report["quarantined"] == 1
    assert report["records_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert report["events"][0]["flags"] == ["source_nul"]


def test_builder_deduplicates_identical_source_bytes_by_default(tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    content = "A useful source fact is retained. " * 20
    first.write_text(content, encoding="utf-8")
    second.write_text(content, encoding="utf-8")
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--source", str(first),
            "--source", str(second),
            "--output", str(output),
            "--min-chars", "10",
        ],
        check=True,
    )

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert records
    assert {record["source_file"] for record in records} == {first.name}
    report = json.loads((tmp_path / "teaching_units.source-report.json").read_text(encoding="utf-8"))
    assert report["records_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert any("duplicate_source" in event["flags"] for event in report["events"])


def test_jsonl_builder_preserves_nested_parent_provenance_and_deduplicates_rows(tmp_path):
    input_jsonl = tmp_path / "chunks.jsonl"
    text = "A parent chunk contains a complete, reviewable source fact. " * 12
    first = {
        "id": "volatile-a",
        "text": text,
        "source_path": "lesson.txt",
        "source_file": "lesson.txt",
        "source_sha256": "a" * 64,
        "chunk_index": 1,
        "chunk_total": 2,
        "source_chunk_index": 4,
        "source_chunk_total": 7,
        "source_chunk_char_start": 1200,
        "source_chunk_char_end": 1800,
        "source_chunk_locator": {"kind": "source_chunk", "char_start": 1200, "char_end": 1800},
        "source_chunk_citation": "lesson.txt :: parent 4",
        "source_chunk_excerpt_sha256": "b" * 64,
        "chunk_span_scope": "input_record_text",
    }
    second = dict(first)
    second.update(
        {
            "id": "volatile-b",
            "chunk_index": 2,
            "source_chunk_index": 5,
            "source_chunk_char_start": 1800,
            "source_chunk_char_end": 2400,
            "source_chunk_locator": {"kind": "source_chunk", "char_start": 1800, "char_end": 2400},
            "source_chunk_citation": "lesson.txt :: parent 5",
        }
    )
    # Same stable source row, different volatile ID: it must not be emitted twice.
    duplicate = dict(first)
    duplicate["id"] = "volatile-duplicate"
    input_jsonl.write_text(
        "\n".join(json.dumps(item) for item in (first, second, duplicate)) + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "teaching_units.jsonl"

    subprocess.run(
        [
            sys.executable,
            str(Path("scripts") / "build_teaching_units.py"),
            "--input-jsonl", str(input_jsonl),
            "--output", str(output),
            "--min-chars", "20",
            "--max-input-chars", "140",
            "--overlap-chars", "10",
        ],
        check=True,
    )

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records) > 2
    assert len({record["unit_id"] for record in records}) == len(records)
    assert {record["source_chunk_index"] for record in records} == {4, 5}
    assert {record["source_id"] for record in records} == {
        records[0]["source_id"],
        next(record["source_id"] for record in records if record["source_chunk_index"] == 5),
    }
    for record in records:
        assert record["chunk_span_scope"] == "input_record_text"
        assert record["source_locator"]["scope"] == "input_record_text"
        assert record["source_chunk_locator"]["kind"] == "source_chunk"
        assert len(record["source_chunk_excerpt_sha256"]) == 64

    report = json.loads((tmp_path / "teaching_units.source-report.json").read_text(encoding="utf-8"))
    assert report["skipped"] == 1
    assert any("duplicate_jsonl_record" in event["flags"] for event in report["events"])
