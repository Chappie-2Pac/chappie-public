from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.build_review_handoff_manifest import build_manifest
from scripts.validate_review_handoff import validate_manifest


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture_files(tmp_path: Path) -> dict[str, Path]:
    records = tmp_path / "records.jsonl"
    records.write_text(
        "\n".join(
            json.dumps(
                {
                    "unit_id": f"u{index}",
                    "source_sha256": "a" * 64,
                    "input": f"source {index}",
                    "output": f"output {index}",
                }
            )
            for index in range(220)
        )
        + "\n",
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
                "packet_sha256": packet_hash,
                "records_sha256": records_hash,
                "evidence_mode": "full_jsonl_record",
                "reviews": reviews,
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
                    "records_sha256": records_hash,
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
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "agreement_metric_below_floor" for error in report["errors"])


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
        source_commit="f" * 40,
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "invalid_review_schema" for error in report["errors"])
