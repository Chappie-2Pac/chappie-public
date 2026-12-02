import json
import subprocess
import sys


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
        {"unit_id": "accepted-a", "quality_status": "accepted", "quality_flags": [], "input": "a", "output": "a"},
        {"unit_id": "accepted-b", "quality_status": "accepted", "quality_flags": [], "input": "b", "output": "b"},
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
            "--limit", "4",
            "--include-accepted",
            "--stratified",
            "--control-count", "1",
        ],
        check=True,
    )

    report = json.loads(packet.read_text(encoding="utf-8"))
    assert report["packet_items"] == 4
    assert report["control_items"] == 1
    assert sum(item["control"] for item in report["items"]) == 1
    assert report["items"][0]["sample_role"] == "control"
    assert {item["quality_flags"][0] for item in report["items"][1:]} == {
        "review_encoding",
        "review_short",
        "review_source_noise",
    }
