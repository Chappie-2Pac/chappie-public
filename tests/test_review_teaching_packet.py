from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def _packet(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "items": [
                    {
                        "id": "u1",
                        "source_file": "one.md",
                        "source_excerpt": "Source one.",
                        "unit_output": "Unit one.",
                        "quality_flags": [],
                    },
                    {
                        "id": "u2",
                        "source_file": "two.md",
                        "source_excerpt": "Source two.",
                        "unit_output": "Unit two.",
                        "quality_flags": ["review_short"],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )


def test_interactive_reviewer_writes_explicit_dimensions_and_can_resume(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    output = tmp_path / "review_a.json"
    _packet(packet)
    input_data = "a\n" + ("p\n" * 5) + "good\n" + "r\n" + "f\n" + ("p\n" * 4) + "bad\n"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-a",
            "--attestation", "reviewer-a-test-attestation",
        ],
        input=input_data,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["reviewer"] == "reviewer-a"
    assert payload["reviewer_kind"] == "human_independent"
    assert payload["reviewed_items"] == 2
    assert payload["pending_items"] == 0
    assert payload["reviews"]["u1"]["decision"] == "accept"
    assert payload["reviews"]["u2"]["dimensions"]["source_faithfulness"] == "fail"
    assert '"pending_items": 0' in result.stdout


def test_interactive_reviewer_persists_empty_checkpoint_on_quit(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    output = tmp_path / "review_b.json"
    _packet(packet)

    subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-b",
            "--attestation", "reviewer-b-test-attestation",
        ],
        input="q\n",
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["reviewed_items"] == 0
    assert payload["pending_items"] == 2
    assert payload["reviews"] == {}


def test_interactive_reviewer_cannot_resume_with_a_different_attestation(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    output = tmp_path / "review.json"
    _packet(packet)

    subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-a",
            "--attestation", "first-attestation",
        ],
        input="q\n",
        text=True,
        capture_output=True,
        check=True,
    )
    first = json.loads(output.read_text(encoding="utf-8"))
    assert len(first["review_session_id"]) == 32
    assert len(first["review_attestation_sha256"]) == 64

    resumed = subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-a",
            "--attestation", "different-attestation",
        ],
        input="q\n",
        text=True,
        capture_output=True,
        check=False,
    )
    assert resumed.returncode == 2
    assert "different reviewer attestation" in resumed.stderr


def test_interactive_reviewer_refuses_automated_checkpoint(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    output = tmp_path / "review.json"
    _packet(packet)
    output.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "reviewer": "reviewer-a",
            "reviewer_kind": "automated_llm",
            "packet_sha256": hashlib.sha256(packet.read_bytes()).hexdigest(),
            "reviews": {
                "u1": {
                    "decision": "accept",
                    "dimensions": {
                        name: "pass"
                        for name in (
                            "source_faithfulness",
                            "specificity",
                            "completeness",
                            "no_invented_claims",
                            "duplicate_free",
                        )
                    },
                },
            },
        }) + "\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-a",
            "--attestation", "reviewer-a-test-attestation",
        ],
        input="q\n",
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert "cannot be resumed" in result.stderr


def test_interactive_reviewer_can_use_hash_bound_full_records(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "quality.jsonl"
    output = tmp_path / "review_full.json"
    packet.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "items": [
                    {
                        "id": "u1",
                        "source_file": "one.md",
                        "source_sha256": "a" * 64,
                        "source_excerpt": "Full source",
                        "unit_output": "Full unit",
                        "source_truncated": True,
                        "unit_truncated": True,
                    }
                ],
            }
        ) + "\n",
        encoding="utf-8",
    )
    records.write_text(
        json.dumps(
            {
                "unit_id": "u1",
                "source_sha256": "a" * 64,
                "input": "Full source text with the rest of the evidence.",
                "output": "Full unit output with the rest of the answer.",
            }
        ) + "\n",
        encoding="utf-8",
    )
    packet_payload = json.loads(packet.read_text(encoding="utf-8"))
    packet_payload["input_sha256"] = hashlib.sha256(records.read_bytes()).hexdigest()
    packet.write_text(json.dumps(packet_payload) + "\n", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-full",
            "--attestation", "reviewer-full-test-attestation",
            "--records", str(records),
        ],
        input="q\n",
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["evidence_mode"] == "full_jsonl_record"
    assert payload["reviewer_kind"] == "human_independent"
    assert payload["records_sha256"] == hashlib.sha256(records.read_bytes()).hexdigest()
    assert "Full source text with the rest of the evidence." in result.stdout
    assert "Full unit output with the rest of the answer." in result.stdout
    assert "full_jsonl_record" in result.stdout


def test_interactive_reviewer_reject_requires_failed_dimension(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    output = tmp_path / "review_contract.json"
    _packet(packet)
    input_data = "r\n" + ("p\n" * 5) + "d\nf\n" + ("p\n" * 4) + "needs repair\nq\n"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/review_teaching_packet.py",
            "--input", str(packet),
            "--output", str(output),
            "--reviewer", "reviewer-contract",
                "--attestation", "reviewer-contract-test-attestation",
        ],
        input=input_data,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["reviewed_items"] == 1
    assert payload["reviews"]["u1"]["decision"] == "reject"
    assert payload["reviews"]["u1"]["dimensions"]["source_faithfulness"] == "fail"
    assert "Reject benötigt mindestens eine fehlgeschlagene" in result.stdout
