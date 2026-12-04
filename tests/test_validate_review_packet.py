import json
import subprocess
import sys


def test_pending_review_packet_blocks_resolution(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    packet.write_text(json.dumps({
        "schema": "teaching-unit-review-v1",
        "items": [{
            "id": "u1",
            "review_decision": "pending",
            "review_dimensions": {
                "source_faithfulness": "pending",
                "specificity": "pending",
                "completeness": "pending",
                "no_invented_claims": "pending",
                "duplicate_free": "pending",
            },
        }],
    }) + "\n", encoding="utf-8")
    result = subprocess.run([sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report), "--require-resolved"], check=False)
    assert result.returncode != 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["promotion"] == "blocked"


def test_resolved_review_packet_is_structurally_valid(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    dimensions = {
        "source_faithfulness": "pass",
        "specificity": "pass",
        "completeness": "pass",
        "no_invented_claims": "pass",
        "duplicate_free": "pass",
    }
    packet.write_text(json.dumps({
        "schema": "teaching-unit-review-v1",
        "items": [
            {"id": "u1", "review_decision": "retain", "review_dimensions": dimensions},
            {"id": "u2", "review_decision": "repair", "review_dimensions": {**dimensions, "specificity": "fail"}},
        ],
    }) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report), "--require-resolved"], check=True)
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "ok"
    assert data["promotion"] == "eligible_for_separate_review"


def test_reject_without_failed_dimension_is_blocked(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    dimensions = {
        name: "pass"
        for name in (
            "source_faithfulness",
            "specificity",
            "completeness",
            "no_invented_claims",
            "duplicate_free",
        )
    }
    packet.write_text(json.dumps({
        "schema": "teaching-unit-review-v1",
        "items": [
            {"id": "u1", "review_decision": "reject", "review_dimensions": dimensions},
            {"id": "u2", "review_decision": "repair", "review_dimensions": dimensions},
        ],
    }) + "\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report), "--require-resolved"],
        check=False,
    )

    assert result.returncode != 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["promotion"] == "blocked"
    assert [error["id"] for error in data["errors"] if error["kind"] == "reject_without_failed_dimension"] == ["u1", "u2"]


def test_malformed_packet_is_reported_without_traceback_or_missing_promotion(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    packet.write_text("[]\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["errors"][0]["kind"] == "packet_not_object"
    assert data["promotion"] == "blocked"


def test_reviewer_packet_ids_are_normalized_before_duplicate_check(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    dimensions = {
        name: "pass"
        for name in (
            "source_faithfulness",
            "specificity",
            "completeness",
            "no_invented_claims",
            "duplicate_free",
        )
    }
    packet.write_text(json.dumps({
        "schema": "teaching-unit-review-v1",
        "items": [
            {"id": "u1", "review_decision": "retain", "review_dimensions": dimensions},
            {"id": " u1 ", "review_decision": "retain", "review_dimensions": dimensions},
        ],
    }) + "\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert any(error["kind"] == "duplicate_id" for error in data["errors"])
