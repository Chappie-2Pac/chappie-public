from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from scripts.evaluate_review_agreement import evaluate


def _review(decision: str = "accept", *, failed: str | None = None) -> dict:
    dimensions = {
        name: ("fail" if name == failed else "pass")
        for name in (
            "source_faithfulness",
            "specificity",
            "completeness",
            "no_invented_claims",
            "duplicate_free",
        )
    }
    return {"decision": decision, "dimensions": dimensions}


def test_two_complete_reviewers_pass_with_perfect_agreement() -> None:
    left = {f"u{i}": _review() for i in range(4)}
    right = {f"u{i}": _review() for i in range(4)}

    report = evaluate(left, right, min_items=4, min_kappa=0.8)

    assert report["status"] == "pass"
    assert report["promotion"] == "eligible_for_separate_review"
    assert report["metrics"]["decision_cohen_kappa"] == 1.0
    assert report["metrics"]["unresolved_disagreements"] == 0


def test_disagreement_requires_adjudication_and_does_not_fake_a_pass() -> None:
    left = {f"u{i}": _review() for i in range(4)}
    right = {f"u{i}": _review() for i in range(4)}
    right["u3"] = _review("reject", failed="specificity")

    pending = evaluate(left, right, min_items=4, min_kappa=0.0)
    assert pending["status"] == "review_pending"
    assert pending["metrics"]["unresolved_disagreements"] == 1

    resolved = evaluate(
        left,
        right,
        adjudication={"u3": _review("reject", failed="specificity")},
        min_items=4,
        min_kappa=0.0,
    )
    assert resolved["status"] == "pass"
    assert resolved["metrics"]["adjudicated_disagreements"] == 1


def test_missing_reviewer_and_dimensions_remain_blocked() -> None:
    left = {"u1": _review()}
    right = {"u2": {"decision": "accept", "dimensions": {}}}

    report = evaluate(left, right, min_items=1, min_kappa=0.0)

    assert report["status"] == "review_pending"
    assert report["promotion"] == "blocked"
    assert report["missing_ids"]["from_a"] == ["u2"]
    assert report["metrics"]["comparable_items"] == 0


def test_packet_identity_and_control_count_are_part_of_the_gate() -> None:
    left = {f"u{i}": _review() for i in range(4)}
    right = {f"u{i}": _review() for i in range(4)}

    passing = evaluate(
        left,
        right,
        expected_ids={"u0", "u1", "u2", "u3"},
        expected_control_ids={"u0"},
        min_items=4,
        min_controls=1,
        min_kappa=0.8,
    )
    assert passing["status"] == "pass"
    assert passing["criteria"]["packet_item_set"] is True
    assert passing["metrics"]["control_items"] == 1

    wrong_packet = evaluate(
        left,
        right,
        expected_ids={"other-0", "other-1", "other-2", "other-3"},
        expected_control_ids={"other-0"},
        min_items=4,
        min_controls=1,
        min_kappa=0.8,
    )
    assert wrong_packet["status"] == "review_pending"
    assert wrong_packet["criteria"]["packet_item_set"] is False


def test_dimension_disagreement_requires_dimension_adjudication() -> None:
    left = {"u0": _review("reject", failed="specificity")}
    right = {"u0": _review("reject")}

    pending = evaluate(left, right, min_items=1, min_kappa=0.0)
    assert pending["status"] == "review_pending"
    assert pending["criteria"]["decision_disagreements_adjudicated"] is True
    assert pending["criteria"]["dimension_disagreements_adjudicated"] is False
    assert pending["metrics"]["unresolved_dimension_disagreements"] == 1

    resolved = evaluate(
        left,
        right,
        adjudication={"u0": {"decision": "reject", "dimensions": {"specificity": "fail"}}},
        min_items=1,
        min_kappa=0.0,
    )
    assert resolved["status"] == "pass"
    assert resolved["metrics"]["adjudicated_dimension_disagreements"] == 1


def test_accept_with_failed_dimension_is_a_contract_error() -> None:
    report = evaluate(
        {"u0": _review("accept", failed="specificity")},
        {"u0": _review("accept", failed="specificity")},
        min_items=1,
        min_kappa=0.0,
    )
    assert report["status"] == "fail"
    assert any(error["kind"] == "accept_with_failed_dimension" for error in report["errors"])


def test_cli_requires_independent_reviewers_and_packet_binding(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    packet.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [{"id": "u0", "control": True}],
        }) + "\n",
        encoding="utf-8",
    )
    packet_hash = hashlib.sha256(packet.read_bytes()).hexdigest()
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

    def write_review(path: Path, reviewer: str, digest: str) -> None:
        path.write_text(
            json.dumps({
                "schema": "teaching-unit-review-v1",
                "reviewer": reviewer,
                "packet_sha256": digest,
                "reviews": {"u0": {"decision": "accept", "dimensions": dimensions}},
            }) + "\n",
            encoding="utf-8",
        )

    review_a = tmp_path / "a.json"
    review_b = tmp_path / "b.json"
    report = tmp_path / "report.json"
    write_review(review_a, "same-person", packet_hash)
    write_review(review_b, "same-person", packet_hash)
    command = [
        sys.executable,
        "scripts/evaluate_review_agreement.py",
        "--packet", str(packet),
        "--review-a", str(review_a),
        "--review-b", str(review_b),
        "--report", str(report),
        "--min-items", "1",
        "--min-controls", "1",
        "--min-kappa", "0",
    ]
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    assert result.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "fail"
    assert any(error["kind"] == "reviewer_identity_not_independent" for error in data["errors"])
    assert data["reviewer_metadata"]["a"]["packet_sha256"] == packet_hash

    write_review(review_b, "other-person", "wrong-packet")
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    assert result.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert any(error["kind"] == "packet_hash_mismatch" for error in data["errors"])
