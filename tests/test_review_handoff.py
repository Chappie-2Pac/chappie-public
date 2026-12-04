from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.build_review_handoff_manifest import build_manifest
from scripts.evaluate_review_agreement import evaluate, load_reviews
from scripts.review_provenance import review_label_digest
from scripts.validate_review_handoff import validate_manifest


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture_files(tmp_path: Path) -> dict[str, Path]:
    records = tmp_path / "records.jsonl"
    source_root = tmp_path / "sources"
    source_root.mkdir()
    record_rows = []
    for index in range(220):
        source_path = source_root / f"lesson-{index}.txt"
        source_path.write_text(f"source {index}\n", encoding="utf-8")
        record_rows.append(
            {
                "unit_id": f"u{index}",
                "source_file": source_path.name,
                "source_path": str(source_path),
                "source_sha256": _sha(source_path),
                "citation": f"lesson-{index}.txt#chunk-0",
                "input": f"source {index}",
                "output": f"output {index}",
            }
        )
    records.write_text(
        "\n".join(json.dumps(row) for row in record_rows) + "\n",
        encoding="utf-8",
    )
    packet = tmp_path / "packet.json"
    packet.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "input_sha256": _sha(records),
                "items": [
                    {
                        "id": f"u{index}",
                        "control": index < 20,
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
                    }
                    for index in range(220)
                ],
            }
        ),
        encoding="utf-8",
    )
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-preflight-v1",
                "packet_sha256": _sha(packet),
                "records_sha256": _sha(records),
                "status": "ok",
                "promotion": "blocked",
                "counts": {"items": 220, "controls": 20},
            }
        ),
        encoding="utf-8",
    )
    validation = tmp_path / "validation.json"
    validation.write_text(
        json.dumps(
            {
                "status": "ok",
                "promotion": "blocked",
                "counts": {"items": 220, "decision_pending": 220},
            }
        ),
        encoding="utf-8",
    )
    return {
        "source_root": source_root,
        "packet": packet,
        "records": records,
        "preflight": preflight,
        "validation": validation,
        "review_a": tmp_path / "review_a.json",
        "review_b": tmp_path / "review_b.json",
        "agreement": tmp_path / "agreement.json",
        "control_gold": tmp_path / "control_gold.json",
    }


def _write_control_gold(files: dict[str, Path]) -> None:
    packet = json.loads(files["packet"].read_text(encoding="utf-8"))
    controls = {
        item["id"]: {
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
        }
        for item in packet["items"]
        if item["control"] is True
    }
    files["control_gold"].write_text(
        json.dumps(
            {
                "schema": "teaching-unit-control-gold-v1",
                "control_gold_author": "control-author",
                "control_gold_author_kind": "human_independent",
                "control_gold_created_at": "2025-12-31T23:00:00+00:00",
                "control_gold_attestation_sha256": "c" * 64,
                "packet_sha256": _sha(files["packet"]),
                "records_sha256": _sha(files["records"]),
                "controls": controls,
            }
        )
        + "\n",
        encoding="utf-8",
    )


def _write_bound_reviews_and_fake_agreement(files: dict[str, Path]) -> None:
    packet = json.loads(files["packet"].read_text(encoding="utf-8"))
    packet_hash = _sha(files["packet"])
    records_hash = _sha(files["records"])
    dimensions = (
        "source_faithfulness",
        "specificity",
        "completeness",
        "no_invented_claims",
        "duplicate_free",
    )
    reviews: dict[str, dict[str, object]] = {}
    for index, item in enumerate(packet["items"]):
        failed = None if index < 20 or index % 2 == 0 else dimensions[(index // 2) % len(dimensions)]
        reviews[item["id"]] = {
            "decision": "accept" if failed is None else "reject",
            "dimensions": {
                name: "fail" if name == failed else "pass"
                for name in dimensions
            },
            "evidence_mode": "full_jsonl_record",
            "evidence_truncated": {"source": False, "unit": False},
        }
    for path, reviewer in (
        (files["review_a"], "human-a"),
        (files["review_b"], "human-b"),
    ):
        path.write_text(
            json.dumps({
                "schema": "teaching-unit-review-v1",
                "reviewer": reviewer,
                "reviewer_kind": "human_independent",
                "role": "review",
                "review_attestation_version": "review-session-v1",
                "review_session_id": ("a" if reviewer == "human-a" else "b") * 32,
                "review_started_at": "2026-01-01T00:00:00+00:00",
                "review_attestation_sha256": ("a" if reviewer == "human-a" else "b") * 64,
                "packet_sha256": packet_hash,
                "records_sha256": records_hash,
                "evidence_mode": "full_jsonl_record",
                "reviews": {
                    record_id: {
                        **review,
                        "reviewer": reviewer,
                        "reviewed_at": "2026-01-01T00:00:00+00:00",
                    }
                    for record_id, review in reviews.items()
                },
                "review_content_sha256": review_label_digest({
                    record_id: {
                        **review,
                        "reviewer": reviewer,
                        "reviewed_at": "2026-01-01T00:00:00+00:00",
                    }
                    for record_id, review in reviews.items()
                }),
            }) + "\n",
            encoding="utf-8",
        )
    _write_control_gold(files)
    files["agreement"].write_text(
        json.dumps({
            "schema_version": 1,
            "status": "pass",
            "promotion": "eligible_for_separate_review",
            "human_gate": "pass",
            "review_mode": "human-gate",
            "packet_sha256": packet_hash,
            "reviewer_metadata": {
                label: {
                    "reviewer": reviewer,
                    "reviewer_kind": "human_independent",
                    "role": "review",
                    "packet_sha256": packet_hash,
                    "records_sha256": records_hash,
                    "evidence_mode": "full_jsonl_record",
                    "rubric_version": "teaching-unit-rubric-v1",
                    "review_attestation_version": "review-session-v1",
                    "review_session_id": ("a" if reviewer == "human-a" else "b") * 32,
                    "review_started_at": "2026-01-01T00:00:00+00:00",
                    "review_attestation_sha256": ("a" if reviewer == "human-a" else "b") * 64,
                    "review_content_sha256": review_label_digest({
                        record_id: {
                            **review,
                            "reviewer": reviewer,
                            "reviewed_at": "2026-01-01T00:00:00+00:00",
                        }
                        for record_id, review in reviews.items()
                    }),
                }
                for label, reviewer in (("a", "human-a"), ("b", "human-b"))
            },
            "criteria": {
                key: True
                for key in (
                    "minimum_items",
                    "same_item_set",
                    "packet_item_set",
                    "minimum_controls",
                    "minimum_non_controls",
                    "complete_dimensions",
                    "decision_kappa",
                    "dimension_kappa",
                    "decision_disagreements_adjudicated",
                    "dimension_disagreements_adjudicated",
                    "disagreements_adjudicated",
                )
            },
            "metrics": {
                "comparable_items": 1,
                "control_items": 1,
                "non_control_items": 1,
                "decision_cohen_kappa": 1.0,
                "decision_disagreements": 0,
                "unresolved_disagreements": 0,
                "dimension_disagreements": 0,
                "unresolved_dimension_disagreements": 0,
                "incomplete_dimension_items": 0,
                "dimension_agreement": {
                    name: {"cohen_kappa": 1.0}
                    for name in dimensions
                },
            },
        }) + "\n",
        encoding="utf-8",
    )


def test_handoff_binds_current_artifacts_and_stays_pending(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="pending-handoff-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "ok"
    assert report["human_gate"] == "blocked"
    assert report["promotion"] == "blocked"
    assert set(report["pending"]) == {
        "reviewer_a", "reviewer_b", "agreement", "adjudication", "control_gold"
    }


def test_handoff_detects_changed_packet(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="changed-packet-test",
        source_commit="f" * 40,
    )
    files["packet"].write_text(files["packet"].read_text(encoding="utf-8") + "\n", encoding="utf-8")

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(error["kind"] == "artifact_hash_mismatch" for error in report["errors"])


def test_handoff_validates_separate_control_gold(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    _write_control_gold(files)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="control-gold-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "ok"
    assert report["human_gate"] == "blocked"
    assert report["review_outputs"]["control_gold"] == "present"
    assert not any(error["kind"].startswith("control_gold_") for error in report["errors"])


def test_handoff_recomputes_agreement_and_rejects_fake_thresholds(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    _write_bound_reviews_and_fake_agreement(files)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=files["review_a"],
        review_b=files["review_b"],
        adjudication=tmp_path / "adjudication.json",
        agreement=files["agreement"],
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="agreement-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "agreement_metric_below_floor" for error in report["errors"])
    assert not any(error["kind"] == "control_label_mismatch" for error in report["errors"])


def test_handoff_accepts_canonical_control_labels_with_passing_agreement(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    _write_bound_reviews_and_fake_agreement(files)
    packet = json.loads(files["packet"].read_text(encoding="utf-8"))
    reviews_a, errors_a, metadata_a = load_reviews(files["review_a"])
    reviews_b, errors_b, metadata_b = load_reviews(files["review_b"])
    agreement = evaluate(
        reviews_a,
        reviews_b,
        errors_a=errors_a,
        errors_b=errors_b,
        expected_ids={item["id"] for item in packet["items"]},
        expected_control_ids={item["id"] for item in packet["items"] if item["control"]},
        min_items=220,
        min_controls=20,
        min_non_controls=200,
        min_kappa=0.8,
        require_full_evidence=True,
    )
    assert agreement["status"] == "pass"
    agreement.update(
        {
            "packet_sha256": _sha(files["packet"]),
            "review_mode": "human-gate",
            "human_gate": "pass",
            "reviewer_metadata": {"a": metadata_a, "b": metadata_b},
        }
    )
    files["agreement"].write_text(json.dumps(agreement) + "\n", encoding="utf-8")
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=files["review_a"],
        review_b=files["review_b"],
        adjudication=tmp_path / "adjudication.json",
        agreement=files["agreement"],
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="canonical-control-gold-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "ok"
    assert report["human_gate"] == "pass"
    assert report["promotion"] == "blocked"


def test_handoff_requires_deterministic_artifacts(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="missing-packet-test",
        source_commit="f" * 40,
    )
    files["packet"].unlink()

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(error["kind"] == "missing_artifact" for error in report["errors"])


def test_handoff_builder_rejects_output_input_collision(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)

    with pytest.raises(ValueError, match="must not overwrite"):
        build_manifest(
            packet_path=files["packet"],
            records_path=files["records"],
            preflight_path=files["preflight"],
            validation_path=files["validation"],
            output_path=files["packet"],
            review_a=tmp_path / "review_a.json",
            review_b=tmp_path / "review_b.json",
            adjudication=tmp_path / "adjudication.json",
            agreement=tmp_path / "agreement.json",
            control_gold=files["control_gold"],
            source_root=files["source_root"],
            artifact_run_id="collision-test",
            source_commit="f" * 40,
        )


def test_handoff_does_not_accept_agreement_without_human_gate(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    for name in ("review_a.json", "review_b.json"):
        (tmp_path / name).write_text("{}\n", encoding="utf-8")
    (tmp_path / "agreement.json").write_text(
        json.dumps({"status": "pass", "human_gate": "blocked"}) + "\n", encoding="utf-8"
    )
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="human-gate-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "agreement_does_not_pass_human_gate" for error in report["errors"])


def test_handoff_rejects_unbound_files_even_with_fake_passing_agreement(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    for name in ("review_a.json", "review_b.json"):
        (tmp_path / name).write_text(
            json.dumps({"status": "pass", "human_gate": "pass"}) + "\n",
            encoding="utf-8",
        )
    (tmp_path / "agreement.json").write_text(
        json.dumps({"status": "pass", "human_gate": "pass"}) + "\n", encoding="utf-8"
    )
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="unbound-review-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "invalid_review_schema" for error in report["errors"])


def test_handoff_rejects_changed_bound_source_file(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=files["review_a"],
        review_b=files["review_b"],
        adjudication=tmp_path / "adjudication.json",
        agreement=files["agreement"],
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="source-tamper-test",
        source_commit="f" * 40,
    )
    first_source = files["source_root"] / "lesson-0.txt"
    first_source.write_text("tampered source\n", encoding="utf-8")

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(error["kind"] == "source_inventory_hash_mismatch" for error in report["errors"])


def test_handoff_rejects_unbound_source_report(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    source_report = tmp_path / "source-report.json"
    source_report.write_text(
        json.dumps({
            "schema": "teaching-source-report-v1",
            "records_sha256": "0" * 64,
            "source_count": 0,
            "quarantined": 0,
            "skipped": 0,
            "events": [],
        }) + "\n",
        encoding="utf-8",
    )
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=files["review_a"],
        review_b=files["review_b"],
        adjudication=tmp_path / "adjudication.json",
        agreement=files["agreement"],
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        source_report=source_report,
        artifact_run_id="source-report-binding-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(
        error["kind"] == "source_report_records_hash_mismatch"
        for error in report["errors"]
    )


def test_handoff_rejects_reused_review_session_and_entry_identity(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    _write_bound_reviews_and_fake_agreement(files)
    review_a = json.loads(files["review_a"].read_text(encoding="utf-8"))
    review_b = json.loads(files["review_b"].read_text(encoding="utf-8"))
    review_b["review_session_id"] = review_a["review_session_id"]
    review_b["review_attestation_sha256"] = review_a["review_attestation_sha256"]
    review_a["reviews"]["u0"].pop("reviewer")
    files["review_a"].write_text(json.dumps(review_a) + "\n", encoding="utf-8")
    files["review_b"].write_text(json.dumps(review_b) + "\n", encoding="utf-8")
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=files["review_a"],
        review_b=files["review_b"],
        adjudication=tmp_path / "adjudication.json",
        agreement=files["agreement"],
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="review-session-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)
    kinds = {error["kind"] for error in report["errors"]}

    assert report["status"] == "invalid"
    assert "review_session_not_independent" in kinds
    assert "review_attestation_not_independent" in kinds
    assert "review_entry_reviewer_mismatch" in kinds


def test_handoff_rejects_agreement_metadata_not_bound_to_review_files(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    _write_bound_reviews_and_fake_agreement(files)
    agreement = json.loads(files["agreement"].read_text(encoding="utf-8"))
    agreement["reviewer_metadata"]["a"]["review_session_id"] = "z" * 32
    files["agreement"].write_text(json.dumps(agreement) + "\n", encoding="utf-8")
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=files["review_a"],
        review_b=files["review_b"],
        adjudication=tmp_path / "adjudication.json",
        agreement=files["agreement"],
        control_gold=files["control_gold"],
        source_root=files["source_root"],
        artifact_run_id="agreement-metadata-binding-test",
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(
        error["kind"] == "agreement_reviewer_metadata_mismatch"
        and error["field"] == "review_session_id"
        for error in report["errors"]
    )
