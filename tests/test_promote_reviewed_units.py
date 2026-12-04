from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.promote_reviewed_units import (
    MIN_PROMOTION_CONTROLS,
    MIN_PROMOTION_ITEMS,
    MIN_PROMOTION_NON_CONTROLS,
    promote,
)
from scripts.review_provenance import review_label_digest


DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)


def test_release_gate_defaults_are_220_items_200_real_units_and_20_controls() -> None:
    assert MIN_PROMOTION_ITEMS == 220
    assert MIN_PROMOTION_NON_CONTROLS == 200
    assert MIN_PROMOTION_CONTROLS == 20


def _review(*, decision: str = "accept", failed: str | None = None) -> dict:
    return {
        "decision": decision,
        "dimensions": {
            name: "fail" if name == failed else "pass"
            for name in DIMENSIONS
        },
        "evidence_mode": "full_jsonl_record",
        "evidence_truncated": {"source": False, "unit": False},
    }


def _fixture(tmp_path: Path) -> dict[str, Path]:
    records_path = tmp_path / "records.jsonl"
    packet_path = tmp_path / "packet.json"
    review_a_path = tmp_path / "review-a.json"
    review_b_path = tmp_path / "review-b.json"
    control_gold_path = tmp_path / "control-gold.json"
    output_path = tmp_path / "promoted.jsonl"
    report_path = tmp_path / "promotion-report.json"

    source_root = tmp_path / "dataset"
    source_root.mkdir(parents=True)
    records: list[dict] = []
    items: list[dict] = []
    for index in range(220):
        record_id = f"unit-{index}"
        source_path = source_root / f"lesson-{index}.txt"
        source_path.write_text(
            f"Source passage {index} contains the documented fact.\n",
            encoding="utf-8",
        )
        source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        records.append(
            {
                "unit_id": record_id,
                "source_id": f"source-{index}",
                "source_file": f"lesson-{index}.txt",
                "source_path": str(source_path),
                "source_sha256": source_hash,
                "citation": f"lesson-{index}.txt#chunk-0",
                "input": f"Source passage {index} contains the documented fact.",
                "output": f"The documented fact in passage {index} is retained.",
                "quality_status": "accepted",
                "quality_flags": [],
                "provenance_flags": [],
                "provenance_status": "verified",
            }
        )
        items.append(
            {
                "id": record_id,
                "control": index < 20,
                "source_sha256": source_hash,
                "source_excerpt": f"Source passage {index} contains the documented fact.",
                "unit_output": f"The documented fact in passage {index} is retained.",
            }
        )
    records_path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )
    packet = {
        "schema": "teaching-unit-review-v1",
        "input_sha256": hashlib.sha256(records_path.read_bytes()).hexdigest(),
        "items": items,
    }
    packet_path.write_text(json.dumps(packet, ensure_ascii=False) + "\n", encoding="utf-8")
    packet_sha256 = hashlib.sha256(packet_path.read_bytes()).hexdigest()
    records_sha256 = hashlib.sha256(records_path.read_bytes()).hexdigest()

    # Keep every real non-control eligible for the release floor while using
    # ten positive and ten negative controls so kappa is defined.
    failed_dimensions = (
        [None] * 10
        + [DIMENSIONS[index % len(DIMENSIONS)] for index in range(10)]
        + [None] * 200
    )
    for path, reviewer in ((review_a_path, "human-a"), (review_b_path, "human-b")):
        session = "a" if reviewer == "human-a" else "b"
        reviews = {}
        for index, failed in enumerate(failed_dimensions):
            review = _review(
                decision="accept" if failed is None else "reject",
                failed=failed,
            )
            if 10 <= index < 20:
                review["dimensions"] = {name: "fail" for name in DIMENSIONS}
            review.update(
                reviewer=reviewer,
                reviewed_at="2026-01-01T00:00:00+00:00",
            )
            reviews[f"unit-{index}"] = review
        path.write_text(
            json.dumps(
                {
                    "schema": "teaching-unit-review-v1",
                    "reviewer": reviewer,
                    "reviewer_kind": "human_independent",
                    "role": "review",
                    "review_attestation_version": "review-session-v1",
                    "review_session_id": session * 32,
                    "review_started_at": "2026-01-01T00:00:00+00:00",
                    "review_attestation_sha256": session * 64,
                    "packet_sha256": packet_sha256,
                    "records_sha256": records_sha256,
                    "evidence_mode": "full_jsonl_record",
                    "reviews": reviews,
                    "review_content_sha256": review_label_digest(reviews),
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
    control_gold_path.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-control-gold-v1",
                "control_gold_author": "control-author",
                "control_gold_author_kind": "human_independent",
                "control_gold_created_at": "2025-12-31T23:00:00+00:00",
                "control_gold_attestation_sha256": "c" * 64,
                "packet_sha256": packet_sha256,
                "records_sha256": records_sha256,
                "controls": {
                    f"unit-{index}": {
                        "decision": "accept" if index < 10 else "reject",
                        "dimensions": {
                            name: "fail" if index >= 10 else "pass"
                            for name in DIMENSIONS
                        },
                    }
                    for index in range(20)
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "records": records_path,
        "packet": packet_path,
        "review_a": review_a_path,
        "review_b": review_b_path,
        "control_gold": control_gold_path,
        "output": output_path,
        "report": report_path,
    }


def test_promotion_requires_two_bound_human_reviews(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    report = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )

    assert report["status"] == "pass"
    assert report["promotion"] == "eligible_for_training"
    assert report["counts"] == {
        "packet": 220,
        "records": 220,
        "accepted": 210,
        "accepted_non_controls": 200,
        "rejected": 10,
    }
    promoted = [json.loads(line) for line in paths["output"].read_text(encoding="utf-8").splitlines()]
    assert [row["unit_id"] for row in promoted] == sorted(
        [f"unit-{index}" for index in range(10)]
        + [f"unit-{index}" for index in range(20, 220)]
    )
    assert promoted[0]["decision"] == "keep"
    assert promoted[0]["review_decision"] == "retain"
    assert promoted[0]["semantic_review_status"] == "human_two_reviewer_agreed"
    assert promoted[0]["approval_basis"] == "independent_human_review"


def test_promotion_blocks_automated_review_and_preserves_existing_output(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    automated = json.loads(paths["review_a"].read_text(encoding="utf-8"))
    automated["reviewer_kind"] = "automated_llm"
    paths["review_a"].write_text(json.dumps(automated) + "\n", encoding="utf-8")
    paths["output"].write_text("sentinel\n", encoding="utf-8")

    report = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )

    assert report["status"] == "blocked"
    assert any(error["kind"] == "reviewer_not_human_independent" for error in report["errors"])
    assert paths["output"].read_text(encoding="utf-8") == "sentinel\n"


def test_promotion_blocks_accepted_unit_with_quality_issue(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    records = [json.loads(line) for line in paths["records"].read_text(encoding="utf-8").splitlines()]
    records[0]["quality_flags"] = ["review_output_grounding"]
    paths["records"].write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )
    # Rebind packet and reviewers to the changed records file, otherwise the
    # stronger hash check should block before the deterministic issue check.
    packet = json.loads(paths["packet"].read_text(encoding="utf-8"))
    packet["input_sha256"] = hashlib.sha256(paths["records"].read_bytes()).hexdigest()
    paths["packet"].write_text(json.dumps(packet) + "\n", encoding="utf-8")
    packet_sha256 = hashlib.sha256(paths["packet"].read_bytes()).hexdigest()
    records_sha256 = hashlib.sha256(paths["records"].read_bytes()).hexdigest()
    for path in (paths["review_a"], paths["review_b"]):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["packet_sha256"] = packet_sha256
        payload["records_sha256"] = records_sha256
        path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    control_gold = json.loads(paths["control_gold"].read_text(encoding="utf-8"))
    control_gold["packet_sha256"] = packet_sha256
    control_gold["records_sha256"] = records_sha256
    paths["control_gold"].write_text(json.dumps(control_gold) + "\n", encoding="utf-8")

    report = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )

    assert report["status"] == "blocked"
    issue = next(error for error in report["errors"] if error["kind"] == "accepted_unit_has_deterministic_issues")
    assert issue["id"] == "unit-0"
    assert "review_output_grounding" in issue["issues"]
    assert not paths["output"].exists()


def test_promotion_requires_independent_controls_and_release_thresholds(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    missing_controls = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
    )
    assert any(error["kind"] == "control_gold_required" for error in missing_controls["errors"])

    lowered = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
        min_items=6,
        min_controls=1,
        min_non_controls=1,
        min_kappa=0.0,
    )
    assert lowered["status"] == "blocked"
    assert {error["kind"] for error in lowered["errors"]} >= {
        "release_minimum_items_override",
        "release_minimum_controls_override",
        "release_minimum_non_controls_override",
        "release_minimum_kappa_override",
    }


def test_promotion_rejects_missing_role_and_malformed_quality_flags(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    review = json.loads(paths["review_a"].read_text(encoding="utf-8"))
    review.pop("role")
    paths["review_a"].write_text(json.dumps(review) + "\n", encoding="utf-8")
    missing_role = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )
    assert any(error["kind"] == "reviewer_role_mismatch" for error in missing_role["errors"])

    paths = _fixture(tmp_path / "malformed")
    records = [json.loads(line) for line in paths["records"].read_text(encoding="utf-8").splitlines()]
    records[0]["quality_flags"] = None
    paths["records"].write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )
    packet = json.loads(paths["packet"].read_text(encoding="utf-8"))
    packet["input_sha256"] = hashlib.sha256(paths["records"].read_bytes()).hexdigest()
    paths["packet"].write_text(json.dumps(packet) + "\n", encoding="utf-8")
    packet_sha256 = hashlib.sha256(paths["packet"].read_bytes()).hexdigest()
    records_sha256 = hashlib.sha256(paths["records"].read_bytes()).hexdigest()
    for path in (paths["review_a"], paths["review_b"]):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["packet_sha256"] = packet_sha256
        payload["records_sha256"] = records_sha256
        path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    control_gold = json.loads(paths["control_gold"].read_text(encoding="utf-8"))
    control_gold["packet_sha256"] = packet_sha256
    control_gold["records_sha256"] = records_sha256
    paths["control_gold"].write_text(json.dumps(control_gold) + "\n", encoding="utf-8")

    malformed = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )
    issue = next(
        error for error in malformed["errors"]
        if error["kind"] == "accepted_unit_has_deterministic_issues"
    )
    assert issue["id"] == "unit-0"
    assert "malformed_quality_flags" in issue["issues"]


def test_promotion_requires_control_labels_and_adjudicates_disagreement(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    control_gold = json.loads(paths["control_gold"].read_text(encoding="utf-8"))
    control_gold["controls"]["unit-0"]["decision"] = "reject"
    control_gold["controls"]["unit-0"]["dimensions"]["source_faithfulness"] = "fail"
    paths["control_gold"].write_text(json.dumps(control_gold) + "\n", encoding="utf-8")
    mismatch = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )
    assert any(error["kind"] == "control_label_mismatch" for error in mismatch["errors"])

    paths = _fixture(tmp_path / "adjudication")
    review_b = json.loads(paths["review_b"].read_text(encoding="utf-8"))
    review_b["reviews"]["unit-20"]["decision"] = "reject"
    review_b["reviews"]["unit-20"]["dimensions"]["source_faithfulness"] = "pass"
    review_b["reviews"]["unit-20"]["dimensions"]["specificity"] = "fail"
    review_b["review_content_sha256"] = review_label_digest(review_b["reviews"])
    paths["review_b"].write_text(json.dumps(review_b) + "\n", encoding="utf-8")
    packet_sha256 = hashlib.sha256(paths["packet"].read_bytes()).hexdigest()
    records_sha256 = hashlib.sha256(paths["records"].read_bytes()).hexdigest()
    adjudication = paths["control_gold"].with_name("adjudication.json")
    adjudication_reviews = {
        "unit-20": {
            **_review(),
            "reviewer": "human-tiebreaker",
            "reviewed_at": "2026-01-02T00:01:00+00:00",
        }
    }
    adjudication_payload = {
        "schema": "teaching-unit-review-v1",
        "reviewer": "human-tiebreaker",
        "reviewer_kind": "human_independent",
        "role": "adjudicator",
        "review_attestation_version": "review-session-v1",
        "review_session_id": "d" * 32,
        "review_started_at": "2026-01-02T00:00:00+00:00",
        "review_attestation_sha256": "d" * 64,
        "packet_sha256": packet_sha256,
        "records_sha256": records_sha256,
        "evidence_mode": "full_jsonl_record",
        "reviews": adjudication_reviews,
        "review_content_sha256": review_label_digest(adjudication_reviews),
    }
    adjudication.write_text(
        json.dumps(adjudication_payload) + "\n",
        encoding="utf-8",
    )
    resolved = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
        adjudication_path=adjudication,
    )
    assert resolved["status"] == "pass"
    assert resolved["agreement"]["metrics"]["unresolved_dimension_disagreements"] == 0


def test_promotion_blocks_when_an_available_source_hash_is_wrong(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    records = [json.loads(line) for line in paths["records"].read_text(encoding="utf-8").splitlines()]
    source_path = Path(records[0]["source_path"])
    source_path.write_text("tampered source\n", encoding="utf-8")

    report = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )

    assert report["status"] == "blocked"
    issue = next(
        error for error in report["errors"]
        if error["kind"] == "accepted_unit_has_deterministic_issues"
    )
    assert issue["id"] == "unit-0"
    assert "source_hash_mismatch" in issue["issues"]


def test_promotion_blocks_when_source_file_is_missing(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    records = [json.loads(line) for line in paths["records"].read_text(encoding="utf-8").splitlines()]
    Path(records[0]["source_path"]).unlink()

    report = promote(
        records_path=paths["records"],
        packet_path=paths["packet"],
        review_a_path=paths["review_a"],
        review_b_path=paths["review_b"],
        output_path=paths["output"],
        report_path=paths["report"],
        control_gold_path=paths["control_gold"],
    )

    assert report["status"] == "blocked"
    issue = next(
        error for error in report["errors"]
        if error["kind"] == "accepted_unit_has_deterministic_issues"
    )
    assert issue["id"] == "unit-0"
    assert "source_file_missing" in issue["issues"]
    assert not paths["output"].exists()
