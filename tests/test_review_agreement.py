from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from scripts.evaluate_review_agreement import evaluate, load_reviews
from scripts.review_provenance import review_label_digest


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


def _varied_reviews() -> dict[str, dict]:
    dimensions = (
        "source_faithfulness",
        "specificity",
        "completeness",
        "no_invented_claims",
        "duplicate_free",
    )
    return {
        f"u{i}": (
            _review("reject", failed=dimensions[i])
            if i < len(dimensions)
            else _review()
        )
        for i in range(10)
    }


def test_two_complete_reviewers_pass_with_perfect_agreement() -> None:
    left = _varied_reviews()
    right = _varied_reviews()

    report = evaluate(left, right, min_items=4, min_kappa=0.8)

    assert report["status"] == "pass"
    assert report["promotion"] == "eligible_for_separate_review"
    assert report["metrics"]["decision_cohen_kappa"] == 1.0
    assert report["metrics"]["unresolved_disagreements"] == 0


def test_release_sized_gate_keeps_real_unit_floor_when_control_floor_changes() -> None:
    left = _varied_reviews()
    right = _varied_reviews()

    report = evaluate(
        left,
        right,
        expected_ids=set(left),
        expected_control_ids={"u0"},
        min_items=220,
        min_controls=40,
        min_kappa=0.0,
    )

    assert report["metrics"]["minimum_non_controls"] == 200
    assert report["criteria"]["minimum_non_controls"] is False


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
    assert resolved["status"] == "review_pending"
    assert resolved["metrics"]["adjudicated_disagreements"] == 1


def test_missing_reviewer_and_dimensions_remain_blocked() -> None:
    left = {"u1": _review()}
    right = {"u2": {"decision": "accept", "dimensions": {}}}

    report = evaluate(left, right, min_items=1, min_kappa=0.0)

    assert report["status"] == "fail"
    assert report["promotion"] == "blocked"
    assert report["missing_ids"]["from_a"] == ["u2"]
    assert report["metrics"]["comparable_items"] == 0


def test_packet_identity_and_control_count_are_part_of_the_gate() -> None:
    left = _varied_reviews()
    right = _varied_reviews()

    passing = evaluate(
        left,
        right,
        expected_ids=set(left),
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
        expected_ids={f"other-{i}" for i in range(10)},
        expected_control_ids={"other-0"},
        min_items=4,
        min_controls=1,
        min_kappa=0.8,
    )
    assert wrong_packet["status"] == "review_pending"
    assert wrong_packet["criteria"]["packet_item_set"] is False

    too_few_real_units = evaluate(
        left,
        right,
        expected_ids=set(left),
        expected_control_ids={"u0"},
        min_items=10,
        min_controls=1,
        min_non_controls=10,
        min_kappa=0.8,
    )
    assert too_few_real_units["status"] == "review_pending"
    assert too_few_real_units["metrics"]["non_control_items"] == 9
    assert too_few_real_units["criteria"]["minimum_non_controls"] is False


def test_dimension_disagreement_requires_dimension_adjudication() -> None:
    left = {"u0": _review("reject", failed="specificity")}
    right = {"u0": _review("reject", failed="completeness")}

    pending = evaluate(left, right, min_items=1, min_kappa=0.0)
    assert pending["status"] == "review_pending"
    assert pending["criteria"]["decision_disagreements_adjudicated"] is True
    assert pending["criteria"]["dimension_disagreements_adjudicated"] is False
    assert pending["metrics"]["unresolved_dimension_disagreements"] == 1

    resolved = evaluate(
        left,
        right,
        adjudication={"u0": {"decision": "reject", "dimensions": {
            "specificity": "fail",
            "completeness": "fail",
        }}},
        min_items=1,
        min_kappa=0.0,
    )
    assert resolved["status"] == "review_pending"
    assert resolved["metrics"]["adjudicated_dimension_disagreements"] == 1
    assert resolved["metrics"]["unresolved_dimension_disagreements"] == 0


def test_accept_with_failed_dimension_is_a_contract_error() -> None:
    report = evaluate(
        {"u0": _review("accept", failed="specificity")},
        {"u0": _review("accept", failed="specificity")},
        min_items=1,
        min_kappa=0.0,
    )
    assert report["status"] == "fail"
    assert any(error["kind"] == "accept_with_failed_dimension" for error in report["errors"])


def test_partial_accept_adjudication_is_a_contract_error() -> None:
    left = {"u0": _review("reject", failed="specificity")}
    right = {"u0": _review("reject", failed="completeness")}
    report = evaluate(
        left,
        right,
        adjudication={"u0": {"decision": "accept", "dimensions": {"specificity": "pass"}}},
        min_items=1,
        min_kappa=0.0,
    )
    assert report["status"] == "fail"
    assert any(
        error["kind"] == "accept_with_incomplete_dimensions"
        for error in report["errors"]
    )


def test_duplicate_json_keys_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "review.json"
    path.write_text(
        '{"schema":"teaching-unit-review-v1","reviews":{"u0":{}, "u0":{}}}\n',
        encoding="utf-8",
    )
    _, errors, _ = load_reviews(path)
    assert errors[0]["kind"] == "duplicate_json_key"


def test_packet_style_review_dimensions_are_normalized(tmp_path: Path) -> None:
    path = tmp_path / "packet-style.json"
    path.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [{
                "id": "u0",
                "review_decision": "retain",
                "review_dimensions": {
                    name: "pass"
                    for name in (
                        "source_faithfulness",
                        "specificity",
                        "completeness",
                        "no_invented_claims",
                        "duplicate_free",
                    )
                },
            }],
        }) + "\n",
        encoding="utf-8",
    )
    reviews, errors, _ = load_reviews(path)
    assert not errors
    assert reviews["u0"]["decision"] == "accept"
    assert all(value == "pass" for value in reviews["u0"]["dimensions"].values())


def test_explicit_pending_review_is_pending_not_malformed(tmp_path: Path) -> None:
    path = tmp_path / "pending.json"
    path.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [{
                "id": "u0",
                "review_decision": "pending",
                "review_dimensions": {
                    name: "pending"
                    for name in (
                        "source_faithfulness",
                        "specificity",
                        "completeness",
                        "no_invented_claims",
                        "duplicate_free",
                    )
                },
            }],
        }) + "\n",
        encoding="utf-8",
    )
    reviews, errors, _ = load_reviews(path)
    assert not errors
    assert reviews["u0"]["decision"] is None


def test_automated_agreement_never_unlocks_human_gate(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    packet.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [
                {"id": f"u{i}", "control": i == 0}
                for i in range(10)
            ],
        }) + "\n",
        encoding="utf-8",
    )
    packet_hash = hashlib.sha256(packet.read_bytes()).hexdigest()
    def write_review(path: Path, reviewer: str) -> None:
        path.write_text(
            json.dumps({
                "schema": "teaching-unit-review-v1",
                "reviewer": reviewer,
                "reviewer_kind": "automated_llm",
                "packet_sha256": packet_hash,
                "reviews": {
                    record_id: review
                    for record_id, review in _varied_reviews().items()
                },
            }) + "\n",
            encoding="utf-8",
        )

    review_a = tmp_path / "a.json"
    review_b = tmp_path / "b.json"
    report = tmp_path / "report.json"
    write_review(review_a, "automated-a")
    write_review(review_b, "automated-b")
    command = [
        sys.executable,
        "scripts/evaluate_review_agreement.py",
        "--packet", str(packet),
        "--review-a", str(review_a),
        "--review-b", str(review_b),
        "--report", str(report),
        "--min-items", "1",
        "--min-controls", "1",
        "--min-non-controls", "9",
        "--min-kappa", "0",
    ]
    diagnostics = subprocess.run(command, check=False, capture_output=True, text=True)
    assert diagnostics.returncode == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "pass"
    assert data["human_gate"] == "blocked"
    assert data["promotion"] == "blocked"

    human_gate = subprocess.run(
        [*command, "--mode", "human-gate"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert human_gate.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "fail"
    assert any(
        error["kind"] == "reviewer_not_human_independent"
        for error in data["errors"]
    )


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
        "--min-non-controls", "9",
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


def test_cli_binds_full_evidence_to_both_reviewers(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    review_a = tmp_path / "a.json"
    review_b = tmp_path / "b.json"
    report = tmp_path / "report.json"
    control_gold = tmp_path / "control-gold.json"
    packet.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [{"id": f"u{i}", "control": i == 0} for i in range(10)],
        }) + "\n",
        encoding="utf-8",
    )
    records.write_text(
        "".join(
            json.dumps({"unit_id": f"u{i}", "input": f"source {i}", "output": f"unit {i}"}) + "\n"
            for i in range(10)
        ),
        encoding="utf-8",
    )
    packet_payload = json.loads(packet.read_text(encoding="utf-8"))
    packet_payload["input_sha256"] = hashlib.sha256(records.read_bytes()).hexdigest()
    packet.write_text(json.dumps(packet_payload) + "\n", encoding="utf-8")
    packet_hash = hashlib.sha256(packet.read_bytes()).hexdigest()
    records_hash = hashlib.sha256(records.read_bytes()).hexdigest()
    control_gold.write_text(
        json.dumps({
            "schema": "teaching-unit-control-gold-v1",
                "control_gold_author": "control-author",
                "control_gold_author_kind": "human_independent",
                "control_gold_created_at": "2025-12-31T23:00:00+00:00",
                "control_gold_attestation_sha256": "c" * 64,
            "packet_sha256": packet_hash,
            "records_sha256": records_hash,
            "controls": {
                "u0": {
                    "decision": "reject",
                    "dimensions": {
                        "source_faithfulness": "fail",
                        "specificity": "pass",
                        "completeness": "pass",
                        "no_invented_claims": "pass",
                        "duplicate_free": "pass",
                    },
                }
            },
        }) + "\n",
        encoding="utf-8",
    )
    full_reviews = {
        record_id: {
            **review,
            "evidence_mode": "full_jsonl_record",
            "evidence_truncated": {"source": False, "unit": False},
        }
        for record_id, review in _varied_reviews().items()
    }
    payload_base = {
        "schema": "teaching-unit-review-v1",
        "reviewer_kind": "human_independent",
        "packet_sha256": packet_hash,
        "records_sha256": records_hash,
        "evidence_mode": "full_jsonl_record",
        "reviews": full_reviews,
    }
    for path, reviewer in ((review_a, "human-a"), (review_b, "human-b")):
        session = "a" if reviewer == "human-a" else "b"
        reviews = {
            record_id: {
                **review,
                "reviewer": reviewer,
                "reviewed_at": "2026-01-01T00:00:00+00:00",
            }
            for record_id, review in full_reviews.items()
        }
        path.write_text(
            json.dumps({
                **payload_base,
                "reviewer": reviewer,
                "review_session_id": session * 32,
                "review_started_at": "2026-01-01T00:00:00+00:00",
                "review_attestation_version": "review-session-v1",
                "review_attestation_sha256": session * 64,
                "reviews": reviews,
                "review_content_sha256": review_label_digest(reviews),
            }) + "\n",
            encoding="utf-8",
        )

    command = [
        sys.executable,
        "scripts/evaluate_review_agreement.py",
        "--packet", str(packet),
        "--records", str(records),
        "--review-a", str(review_a),
        "--review-b", str(review_b),
        "--control-gold", str(control_gold),
        "--report", str(report),
        "--mode", "human-gate",
        "--min-items", "4",
        "--min-controls", "1",
        "--min-non-controls", "1",
        "--min-kappa", "0",
    ]
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    assert result.returncode == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["human_gate"] == "pass"
    assert data["reviewer_metadata"]["a"]["records_sha256"] == records_hash

    changed = json.loads(review_b.read_text(encoding="utf-8"))
    changed["records_sha256"] = "0" * 64
    review_b.write_text(json.dumps(changed) + "\n", encoding="utf-8")
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    assert result.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert any(error["kind"] == "records_hash_mismatch" for error in data["errors"])


def test_cli_rejects_missing_full_records_and_unbound_review_items(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    review_a = tmp_path / "a.json"
    review_b = tmp_path / "b.json"
    report = tmp_path / "report.json"
    packet.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [{"id": f"u{i}", "control": i == 0} for i in range(2)],
        }) + "\n",
        encoding="utf-8",
    )
    records.write_text(
        json.dumps({"unit_id": "u0", "input": "source", "output": "unit"}) + "\n",
        encoding="utf-8",
    )
    packet_payload = json.loads(packet.read_text(encoding="utf-8"))
    packet_payload["input_sha256"] = hashlib.sha256(records.read_bytes()).hexdigest()
    packet.write_text(json.dumps(packet_payload) + "\n", encoding="utf-8")
    packet_hash = hashlib.sha256(packet.read_bytes()).hexdigest()
    records_hash = hashlib.sha256(records.read_bytes()).hexdigest()
    review_payload = {
        "schema": "teaching-unit-review-v1",
        "reviewer": "human-a",
        "reviewer_kind": "human_independent",
        "packet_sha256": packet_hash,
        "records_sha256": records_hash,
        "evidence_mode": "full_jsonl_record",
        "reviews": {
            "u0": {
                **_review(),
                "evidence_mode": "packet_excerpt",
                "evidence_truncated": {"source": False, "unit": False},
            },
            "u1": _review(),
        },
    }
    review_a.write_text(json.dumps(review_payload) + "\n", encoding="utf-8")
    review_b.write_text(json.dumps({**review_payload, "reviewer": "human-b"}) + "\n", encoding="utf-8")
    command = [
        sys.executable,
        "scripts/evaluate_review_agreement.py",
        "--packet", str(packet),
        "--records", str(records),
        "--review-a", str(review_a),
        "--review-b", str(review_b),
        "--report", str(report),
        "--mode", "human-gate",
        "--min-items", "1",
        "--min-controls", "1",
        "--min-kappa", "0",
    ]
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    assert result.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert any(error["kind"] == "full_records_missing_ids" for error in data["errors"])
    assert any(error["kind"] == "review_item_evidence_not_full" for error in data["errors"])


def test_human_gate_requires_full_records_argument(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    review_a = tmp_path / "a.json"
    review_b = tmp_path / "b.json"
    report = tmp_path / "report.json"
    packet.write_text(
        json.dumps({
            "schema": "teaching-unit-review-v1",
            "items": [{"id": f"u{i}", "control": i == 0} for i in range(10)],
        }) + "\n",
        encoding="utf-8",
    )
    packet_hash = hashlib.sha256(packet.read_bytes()).hexdigest()
    for path, reviewer in ((review_a, "human-a"), (review_b, "human-b")):
        path.write_text(
            json.dumps({
                "schema": "teaching-unit-review-v1",
                "reviewer": reviewer,
                "reviewer_kind": "human_independent",
                "packet_sha256": packet_hash,
                "reviews": _varied_reviews(),
            }) + "\n",
            encoding="utf-8",
        )

    command = [
        sys.executable,
        "scripts/evaluate_review_agreement.py",
        "--packet", str(packet),
        "--review-a", str(review_a),
        "--review-b", str(review_b),
        "--report", str(report),
        "--min-items", "4",
        "--min-controls", "1",
        "--min-non-controls", "9",
        "--min-kappa", "0",
    ]
    diagnostics = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    assert diagnostics.returncode == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "pass"
    assert data["human_gate"] == "blocked"
    assert data["promotion"] == "blocked"

    result = subprocess.run(
        [*command, "--mode", "human-gate"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert any(error["kind"] == "full_records_file_required" for error in data["errors"])
