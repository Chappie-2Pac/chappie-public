from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.build_teaching_review_packet import build


def test_teaching_review_packet_is_bounded_and_pending(tmp_path):
    source = tmp_path / "quality.jsonl"
    packet = tmp_path / "review.json"
    rows = [
        {
            "unit_id": "accepted",
            "quality_status": "accepted",
            "quality_flags": [],
            "input": "accepted source",
            "output": "accepted output",
        },
        {
            "unit_id": "review-high",
            "quality_status": "review",
            "quality_flags": ["review_extractive_fidelity"],
            "source_file": "lesson.txt",
            "source_path": "/tmp/lesson.txt",
            "source_sha256": "a" * 64,
            "input": "source passage that is longer than the packet excerpt",
            "output": "output passage that is longer than the packet excerpt",
            "teaching_unit_extractive_evidence": {"output_line_match_ratio": 0.0},
        },
        {
            "unit_id": "review-low",
            "quality_status": "review",
            "quality_flags": ["review_short"],
            "source_file": "other.txt",
            "input": "another source",
            "output": "short",
        },
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "scripts/build_teaching_review_packet.py",
            "--input", str(source),
            "--output", str(packet),
            "--excerpt-chars", "12",
            "--limit", "1",
        ],
        check=True,
    )

    report = json.loads(packet.read_text(encoding="utf-8"))
    assert report["total_records"] == 3
    assert report["flagged_records"] == 2
    assert report["input_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert report["packet_items"] == 1
    assert report["items"][0]["id"] == "review-high"
    assert report["items"][0]["review_decision"] == "pending"
    assert all(value == "pending" for value in report["items"][0]["review_dimensions"].values())
    assert len(report["items"][0]["source_excerpt"]) <= 12
    assert report["items"][0]["extractive_evidence"]["output_line_match_ratio"] == 0.0


def test_stratified_packet_reserves_explicit_controls(tmp_path):
    source = tmp_path / "quality.jsonl"
    packet = tmp_path / "review.json"
    rows = [
        {
            "unit_id": "accepted-a",
            "quality_status": "accepted",
            "quality_flags": [],
            "provenance_flags": [],
            "provenance_status": "verified",
            "input_boundary_safe": True,
            "output_boundary_safe": True,
            "output_truncated": False,
            "source_id": "source-a",
            "source_file": "accepted-a.txt",
            "source_path": "accepted-a.txt",
            "source_sha256": "a" * 64,
            "citation": "accepted-a.txt#0",
            "input": "a",
            "output": "a",
        },
        {
            "unit_id": "accepted-b",
            "quality_status": "accepted",
            "quality_flags": [],
            "provenance_flags": [],
            "provenance_status": "verified",
            "input_boundary_safe": True,
            "output_boundary_safe": True,
            "output_truncated": False,
            "source_id": "source-b",
            "source_file": "accepted-b.txt",
            "source_path": "accepted-b.txt",
            "source_sha256": "b" * 64,
            "citation": "accepted-b.txt#0",
            "input": "b",
            "output": "b",
        },
        {"unit_id": "short", "quality_status": "review", "quality_flags": ["review_short"], "input": "s", "output": "s"},
        {"unit_id": "noise", "quality_status": "review", "quality_flags": ["review_source_noise"], "input": "n", "output": "n"},
        {"unit_id": "encoding", "quality_status": "review", "quality_flags": ["review_encoding"], "input": "e", "output": "e"},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "scripts/build_teaching_review_packet.py",
            "--input", str(source),
            "--output", str(packet),
            "--limit", "5",
            "--include-accepted",
            "--stratified",
            "--control-count", "1",
        ],
        check=True,
    )

    report = json.loads(packet.read_text(encoding="utf-8"))
    assert report["packet_items"] == 5
    assert report["control_items"] == 1
    assert sum(item["control"] for item in report["items"]) == 1
    assert report["items"][0]["sample_role"] == "control"
    non_controls = report["items"][1:]
    assert any(item["quality_status"] == "accepted" for item in non_controls)
    assert {
        item["quality_flags"][0]
        for item in non_controls
        if item["quality_flags"]
    } == {
        "review_encoding",
        "review_short",
        "review_source_noise",
    }


def test_release_ready_packet_separates_clean_units_and_negative_controls(tmp_path):
    source = tmp_path / "quality.jsonl"
    packet = tmp_path / "review.json"
    rows = [
        {
            "unit_id": f"accepted-{index}",
            "quality_status": "accepted",
            "quality_flags": [],
            "provenance_flags": [],
            "provenance_status": "verified",
            "input_boundary_safe": True,
            "output_boundary_safe": True,
            "output_truncated": False,
            "source_id": f"source-{index}",
            "source_file": f"accepted-{index}.txt",
            "source_path": f"accepted-{index}.txt",
            "source_sha256": f"{index + 1:064x}",
            "citation": f"accepted-{index}.txt#0",
            "input": f"accepted source {index}",
            "output": f"accepted output {index}",
        }
        for index in range(6)
    ] + [
        {
            "unit_id": f"review-{index}",
            "quality_status": "review",
            "quality_flags": ["review_short"],
            "input": f"review source {index}",
            "output": f"review output {index}",
        }
        for index in range(2)
    ]
    _write_records(source, rows)

    report = build(
        source,
        packet,
        limit=6,
        accepted_only=True,
        control_count=1,
        negative_control_count=1,
    )

    assert report["accepted_only"] is True
    assert report["control_items"] == 2
    assert report["negative_control_count_requested"] == 1
    assert sum(item["quality_status"] == "accepted" for item in report["items"]) == 5
    assert sum(item["control"] for item in report["items"]) == 2
    assert sum(
        item["control"] and item["quality_status"] == "review"
        for item in report["items"]
    ) == 1
def _write_records(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")


def test_builder_uses_structured_unit_fields_and_marks_truncation(tmp_path: Path) -> None:
    source = tmp_path / "quality.jsonl"
    output = tmp_path / "packet.json"
    _write_records(
        source,
        [
            {
                "unit_id": "accepted-1",
                "quality_status": "accepted",
                "quality_flags": [],
                "provenance_flags": [],
                "provenance_status": "verified",
                "input_boundary_safe": True,
                "output_boundary_safe": True,
                "output_truncated": False,
                "source_id": "source-accepted-1",
                "source_file": "accepted-1.txt",
                "source_path": "accepted-1.txt",
                "source_sha256": "a" * 64,
                "citation": "accepted-1.txt#0",
                "source_excerpt": "source text that is longer",
                "core_idea": "unit text that is longer",
            },
            {
                "unit_id": "review-1",
                "quality_status": "review",
                "source_text": "review source text",
                "key_points": ["first point", "second point"],
                "quality_flags": ["review_short"],
            },
        ],
    )

    report = build(
        source,
        output,
        excerpt_chars=8,
        limit=2,
        include_accepted=True,
        control_count=1,
    )

    assert report["control_items"] == 1
    assert report["packet_items"] == 2
    accepted, review = report["items"]
    assert accepted["source_excerpt"] == "source t"
    assert accepted["unit_output"] == "unit tex"
    assert accepted["source_truncated"] is True
    assert accepted["unit_truncated"] is True
    assert review["source_excerpt"] == "review s"
    assert review["unit_output"] == "first po"
    assert review["control"] is False


def test_builder_fails_closed_for_duplicate_ids_and_control_shortfall(tmp_path: Path) -> None:
    source = tmp_path / "quality.jsonl"
    output = tmp_path / "packet.json"
    _write_records(
        source,
        [
            {"unit_id": "same", "quality_status": "review", "input": "a", "output": "b"},
            {"unit_id": "same", "quality_status": "review", "input": "c", "output": "d"},
        ],
    )
    with pytest.raises(ValueError, match="duplicate ids"):
        build(source, output)

    _write_records(
        source,
        [{"unit_id": "only-review", "quality_status": "review", "input": "a", "output": "b"}],
    )
    with pytest.raises(ValueError, match="accepted controls"):
        build(source, output, limit=1, include_accepted=True, control_count=1)


def test_builder_rejects_invalid_utf8_in_jsonl(tmp_path: Path) -> None:
    source = tmp_path / "quality.jsonl"
    output = tmp_path / "review.json"
    source.write_bytes(
        b'{"unit_id":"valid","quality_status":"review","input":"ok","output":"ok"}\n'
        b'{"unit_id":"bad","quality_status":"review","input":"bad\xff","output":"bad"}\n'
    )

    with pytest.raises(ValueError, match="Invalid UTF-8"):
        build(source, output)


def test_builder_rejects_selected_records_without_stable_ids(tmp_path: Path) -> None:
    source = tmp_path / "quality.jsonl"
    output = tmp_path / "packet.json"
    _write_records(source, [{"quality_status": "review", "input": "a", "output": "b"}])

    with pytest.raises(ValueError, match="stable id"):
        build(source, output)
