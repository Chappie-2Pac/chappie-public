#!/usr/bin/env python3
"""Validate the identity of a Teaching-Unit review handoff.

This validator checks hashes, schemas, counts, and artifact relationships. It
does not infer semantic labels and it does not turn a handoff into a release:
the human gate remains blocked until two independent human review files and a
passing agreement report are present.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.evaluate_review_agreement import evaluate, load_reviews
from scripts.build_review_handoff_manifest import _read_record_provenance, _source_inventory
from scripts.review_provenance import (
    SHA256_RE,
    validate_control_gold_metadata,
    validate_review_content,
    validate_review_entries,
    validate_review_pair,
    validate_review_session,
)

SCHEMA = "teaching-unit-review-handoff-v1"
PACKET_SCHEMA = "teaching-unit-review-v1"
PREFLIGHT_SCHEMA = "teaching-unit-review-preflight-v1"
CONTROL_SCHEMA = "teaching-unit-control-gold-v1"
REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
MIN_ITEMS = 220
MIN_NON_CONTROLS = 200
MIN_CONTROLS = 20
MIN_KAPPA = 0.8
SOURCE_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
_DECISION_ALIASES = {
    "accept": "accept",
    "accepted": "accept",
    "retain": "accept",
    "reject": "reject",
    "rejected": "reject",
    "repair": "reject",
}
_PASS_VALUES = {"pass", "passed", "ok"}
_FAIL_VALUES = {"fail", "failed", "reject", "rejected"}


def _normalize_decision(value: object) -> str | None:
    return _DECISION_ALIASES.get(str(value or "").strip().casefold())


def _normalize_dimension(value: object) -> str | None:
    normalized = str(value or "").strip().casefold()
    if normalized in _PASS_VALUES:
        return "pass"
    if normalized in _FAIL_VALUES:
        return "fail"
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve(raw: object, base_dir: Path) -> Path | None:
    value = str(raw or "").strip()
    if not value or value.startswith("<"):
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def _load(path: Path) -> object:
    def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise json.JSONDecodeError(f"duplicate JSON key: {key}", "", 0)
            result[key] = value
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)


def _validate_review_payload(
    *,
    label: str,
    path: Path,
    expected_packet_hash: str | None,
    expected_records_hash: str | None,
    expected_ids: set[str] | None,
    errors: list[dict[str, Any]],
) -> tuple[str | None, int, dict[str, dict[str, Any]]]:
    """Validate reviewer metadata without judging the semantic labels."""

    try:
        payload = _load(path)
    except (OSError, json.JSONDecodeError) as exc:
        errors.append({"kind": "invalid_review_file", "reviewer": label, "error": str(exc)})
        return None, 0, {}
    if not isinstance(payload, dict):
        errors.append({"kind": "review_file_not_object", "reviewer": label})
        return None, 0, {}
    if payload.get("schema") != "teaching-unit-review-v1":
        errors.append({
            "kind": "invalid_review_schema",
            "reviewer": label,
            "schema": payload.get("schema"),
        })
    reviewer_id = str(payload.get("reviewer") or "").strip()
    if not reviewer_id:
        errors.append({"kind": "missing_reviewer_identity", "reviewer": label})
    if payload.get("reviewer_kind") != "human_independent":
        errors.append({
            "kind": "reviewer_not_human_independent",
            "reviewer": label,
            "reviewer_kind": payload.get("reviewer_kind"),
        })
    errors.extend(
        validate_review_session(
            payload,
            label=label,
            expected_packet_sha256=expected_packet_hash,
            require_human=True,
        )
    )
    if label in {"reviewer_a", "reviewer_b"} and payload.get("role") != "review":
        errors.append({"kind": "invalid_reviewer_role", "reviewer": label, "role": payload.get("role")})
    if label == "adjudication" and payload.get("role") != "adjudicator":
        errors.append({"kind": "invalid_adjudicator_role", "role": payload.get("role")})
    if expected_packet_hash and payload.get("packet_sha256") != expected_packet_hash:
        errors.append({"kind": "review_packet_hash_mismatch", "reviewer": label})
    if expected_records_hash and payload.get("records_sha256") != expected_records_hash:
        errors.append({"kind": "review_records_hash_mismatch", "reviewer": label})
    if expected_records_hash and payload.get("evidence_mode") != "full_jsonl_record":
        errors.append({
            "kind": "review_not_bound_to_full_records",
            "reviewer": label,
            "evidence_mode": payload.get("evidence_mode"),
        })
    reviews = payload.get("reviews")
    if not isinstance(reviews, dict):
        errors.append({"kind": "review_items_missing", "reviewer": label})
        return reviewer_id or None, 0, {}
    normalized_ids = {str(record_id).strip() for record_id in reviews if str(record_id).strip()}
    if expected_ids is not None:
        unknown_ids = sorted(normalized_ids - expected_ids)
        if unknown_ids:
            errors.append({
                "kind": "review_contains_unknown_ids",
                "reviewer": label,
                "ids": unknown_ids[:20],
            })
        if payload.get("packet_items") not in {None, len(expected_ids)}:
            errors.append({
                "kind": "review_packet_count_mismatch",
                "reviewer": label,
                "expected": len(expected_ids),
                "actual": payload.get("packet_items"),
            })
    labels: dict[str, dict[str, Any]] = {}
    for record_id, raw_review in reviews.items():
        if not isinstance(raw_review, dict):
            continue
        dimensions_raw = raw_review.get("dimensions", raw_review.get("review_dimensions"))
        dimensions = {
            name: _normalize_dimension(dimensions_raw.get(name))
            for name in REVIEW_DIMENSIONS
        } if isinstance(dimensions_raw, dict) else {name: None for name in REVIEW_DIMENSIONS}
        labels[str(record_id).strip()] = {
            "decision": _normalize_decision(raw_review.get("decision", raw_review.get("review_decision"))),
            "dimensions": dimensions,
            "reviewer": raw_review.get("reviewer"),
            "reviewed_at": raw_review.get("reviewed_at"),
        }
    errors.extend(validate_review_entries(labels, reviewer=reviewer_id or "", label=label))
    errors.extend(validate_review_content(payload, labels, label=label))
    return reviewer_id or None, len(normalized_ids), labels


def _validate_control_gold_payload(
    *,
    path: Path,
    expected_packet_hash: str | None,
    expected_records_hash: str | None,
    expected_control_ids: set[str],
    errors: list[dict[str, Any]],
    reviewer_metadata: tuple[dict[str, Any], ...] = (),
) -> tuple[bool, dict[str, dict[str, Any]]]:
    """Validate the separately authored control labels without generating them."""

    try:
        payload = _load(path)
    except (OSError, json.JSONDecodeError) as exc:
        errors.append({"kind": "invalid_control_gold_file", "error": str(exc)})
        return False, {}
    if not isinstance(payload, dict):
        errors.append({"kind": "control_gold_not_object"})
        return False, {}
    valid = True
    if payload.get("schema") != CONTROL_SCHEMA:
        errors.append({
            "kind": "invalid_control_gold_schema",
            "schema": payload.get("schema"),
        })
        valid = False
    if expected_packet_hash and payload.get("packet_sha256") != expected_packet_hash:
        errors.append({"kind": "control_gold_packet_hash_mismatch"})
        valid = False
    if expected_records_hash and payload.get("records_sha256") != expected_records_hash:
        errors.append({"kind": "control_gold_records_hash_mismatch"})
        valid = False
    provenance_errors = validate_control_gold_metadata(
        payload,
        expected_packet_sha256=expected_packet_hash,
        expected_records_sha256=expected_records_hash,
        reviewer_metadata=reviewer_metadata,
        require_human=True,
    )
    errors.extend(provenance_errors)
    if provenance_errors:
        valid = False
    controls = payload.get("controls")
    if not isinstance(controls, dict):
        errors.append({"kind": "control_gold_controls_missing"})
        return False, {}
    actual_ids = {str(record_id).strip() for record_id in controls if str(record_id).strip()}
    if actual_ids != expected_control_ids:
        errors.append({
            "kind": "control_gold_ids_mismatch",
            "expected": sorted(expected_control_ids),
            "actual": sorted(actual_ids),
        })
        valid = False
    normalized: dict[str, dict[str, Any]] = {}
    for record_id in sorted(expected_control_ids):
        entry = controls.get(record_id)
        if not isinstance(entry, dict):
            errors.append({"kind": "control_gold_entry_incomplete", "control": record_id})
            valid = False
            continue
        decision = _normalize_decision(entry.get("decision"))
        dimensions_raw = entry.get("dimensions")
        if decision not in {"accept", "reject"} or not isinstance(dimensions_raw, dict):
            errors.append({"kind": "control_gold_entry_incomplete", "control": record_id})
            valid = False
            continue
        dimensions = {
            name: _normalize_dimension(dimensions_raw.get(name))
            for name in REVIEW_DIMENSIONS
        }
        if any(value not in {"pass", "fail"} for value in dimensions.values()):
            errors.append({"kind": "control_gold_dimensions_incomplete", "control": record_id})
            valid = False
            continue
        if decision == "accept" and any(value != "pass" for value in dimensions.values()):
            errors.append({"kind": "control_gold_accept_has_failure", "control": record_id})
            valid = False
        if decision == "reject" and not any(value == "fail" for value in dimensions.values()):
            errors.append({"kind": "control_gold_reject_has_no_failure", "control": record_id})
            valid = False
        normalized[record_id] = {"decision": decision, "dimensions": dimensions}
    return valid, normalized


def _validate_agreement_payload(
    *,
    agreement: object,
    expected_packet_hash: str | None,
    expected_item_count: int,
    expected_control_count: int,
    errors: list[dict[str, Any]],
) -> bool:
    """Reject a forged/low-threshold agreement report at the handoff boundary."""

    if not isinstance(agreement, dict):
        errors.append({"kind": "agreement_not_object"})
        return False
    valid = True
    if agreement.get("schema_version") != 1:
        errors.append({"kind": "agreement_schema_version_invalid"})
        valid = False
    if agreement.get("review_mode") != "human-gate":
        errors.append({"kind": "agreement_not_human_gate"})
        valid = False
    if agreement.get("promotion") != "eligible_for_separate_review":
        errors.append({"kind": "agreement_promotion_state_invalid"})
        valid = False
    if expected_packet_hash and agreement.get("packet_sha256") != expected_packet_hash:
        errors.append({"kind": "agreement_packet_hash_mismatch"})
        valid = False
    criteria = agreement.get("criteria")
    required_criteria = (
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
    if not isinstance(criteria, dict):
        errors.append({"kind": "agreement_criteria_missing"})
        return False
    for key in required_criteria:
        if criteria.get(key) is not True:
            errors.append({"kind": "agreement_criterion_failed", "criterion": key})
            valid = False
    metrics = agreement.get("metrics")
    if not isinstance(metrics, dict):
        errors.append({"kind": "agreement_metrics_missing"})
        return False
    metric_floors = {
        "comparable_items": expected_item_count,
        "control_items": max(MIN_CONTROLS, expected_control_count),
        "non_control_items": MIN_NON_CONTROLS,
    }
    for key, floor in metric_floors.items():
        try:
            value = int(metrics.get(key, -1))
        except (TypeError, ValueError):
            value = -1
        if value < floor:
            errors.append({"kind": "agreement_metric_below_floor", "metric": key, "minimum": floor})
            valid = False
    try:
        decision_kappa = float(metrics.get("decision_cohen_kappa"))
    except (TypeError, ValueError):
        decision_kappa = -1.0
    if decision_kappa < MIN_KAPPA:
        errors.append({"kind": "agreement_decision_kappa_below_floor", "minimum": MIN_KAPPA})
        valid = False
    dimensions = metrics.get("dimension_agreement")
    if not isinstance(dimensions, dict):
        errors.append({"kind": "agreement_dimension_metrics_missing"})
        valid = False
    else:
        for name in REVIEW_DIMENSIONS:
            metric = dimensions.get(name)
            try:
                kappa = float(metric.get("cohen_kappa")) if isinstance(metric, dict) else -1.0
            except (TypeError, ValueError):
                kappa = -1.0
            if kappa < MIN_KAPPA:
                errors.append({
                    "kind": "agreement_dimension_kappa_below_floor",
                    "dimension": name,
                    "minimum": MIN_KAPPA,
                })
                valid = False
    for key in (
        "decision_disagreements",
        "unresolved_disagreements",
        "dimension_disagreements",
        "unresolved_dimension_disagreements",
        "incomplete_dimension_items",
    ):
        try:
            value = int(metrics.get(key, -1))
        except (TypeError, ValueError):
            value = -1
        if value != 0:
            errors.append({"kind": "agreement_unresolved_items", "metric": key, "actual": value})
            valid = False
    return valid


def _recompute_agreement(
    *,
    reviewer_a_path: Path,
    reviewer_b_path: Path,
    adjudication_path: Path | None,
    packet_ids: set[str],
    control_ids: set[str],
) -> dict[str, Any]:
    reviews_a, errors_a, _metadata_a = load_reviews(reviewer_a_path)
    reviews_b, errors_b, _metadata_b = load_reviews(reviewer_b_path)
    adjudication = None
    if adjudication_path is not None:
        adjudication, _errors_c, _metadata_c = load_reviews(adjudication_path)
    return evaluate(
        reviews_a,
        reviews_b,
        errors_a=errors_a,
        errors_b=errors_b,
        adjudication=adjudication,
        expected_ids=packet_ids,
        expected_control_ids=control_ids,
        min_items=MIN_ITEMS,
        min_controls=MIN_CONTROLS,
        min_non_controls=MIN_NON_CONTROLS,
        min_kappa=MIN_KAPPA,
        require_full_evidence=True,
    )


def _check_file(
    *,
    label: str,
    descriptor: object,
    base_dir: Path,
    errors: list[dict[str, Any]],
    pending: list[str],
    missing_is_error: bool = True,
) -> tuple[Path | None, str | None]:
    if not isinstance(descriptor, dict):
        if missing_is_error:
            errors.append({"kind": "missing_artifact_descriptor", "artifact": label})
        else:
            pending.append(label)
        return None, None
    path = _resolve(descriptor.get("path"), base_dir)
    if path is None:
        if missing_is_error:
            errors.append({"kind": "unresolved_artifact_path", "artifact": label})
        else:
            pending.append(label)
        return None, None
    if not path.is_file():
        if missing_is_error:
            errors.append({"kind": "missing_artifact", "artifact": label, "path": str(path)})
        else:
            pending.append(label)
        return path, None
    actual = sha256_file(path)
    expected = str(descriptor.get("sha256") or "").strip()
    if expected and actual != expected:
        errors.append({
            "kind": "artifact_hash_mismatch",
            "artifact": label,
            "expected": expected,
            "actual": actual,
        })
    return path, actual


def validate_manifest(path: Path, *, base_dir: Path | None = None) -> dict[str, Any]:
    base = (base_dir or path.parent).resolve()
    errors: list[dict[str, Any]] = []
    pending: list[str] = []
    manifest_hash: str | None = None
    try:
        manifest = _load(path)
        manifest_hash = sha256_file(path)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "schema": "teaching-unit-review-handoff-validation-v1",
            "input": str(path),
            "manifest_sha256": manifest_hash,
            "source_commit": None,
            "status": "invalid",
            "human_gate": "blocked",
            "promotion": "blocked",
            "errors": [{"kind": "invalid_manifest", "error": str(exc)}],
            "pending": [],
        }
    if not isinstance(manifest, dict):
        errors.append({"kind": "manifest_not_object"})
        manifest = {}
    if manifest.get("schema") != SCHEMA:
        errors.append({"kind": "invalid_schema", "schema": manifest.get("schema")})
    source_commit = str(manifest.get("source_commit") or "").strip().casefold()
    if not SOURCE_COMMIT_RE.fullmatch(source_commit):
        errors.append({
            "kind": "invalid_source_commit",
            "source_commit": manifest.get("source_commit"),
        })

    packet_descriptor = manifest.get("packet")
    records_descriptor = manifest.get("records")
    preflight_descriptor = manifest.get("preflight")
    validation_descriptor = manifest.get("validation")
    packet_path, packet_hash = _check_file(
        label="packet", descriptor=packet_descriptor, base_dir=base, errors=errors, pending=pending
    )
    records_path, records_hash = _check_file(
        label="records", descriptor=records_descriptor, base_dir=base, errors=errors, pending=pending
    )
    preflight_path, preflight_hash = _check_file(
        label="preflight", descriptor=preflight_descriptor, base_dir=base, errors=errors, pending=pending
    )
    validation_path, validation_hash = _check_file(
        label="validation", descriptor=validation_descriptor, base_dir=base, errors=errors, pending=pending
    )

    packet: dict[str, Any] = {}
    if packet_path and packet_path.is_file():
        try:
            loaded = _load(packet_path)
            if isinstance(loaded, dict):
                packet = loaded
            else:
                errors.append({"kind": "packet_not_object"})
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"kind": "invalid_packet", "error": str(exc)})
    if packet_hash and isinstance(packet_descriptor, dict):
        if packet_descriptor.get("schema") != PACKET_SCHEMA:
            errors.append({"kind": "invalid_packet_schema", "schema": packet_descriptor.get("schema")})
        if packet.get("schema") != PACKET_SCHEMA:
            errors.append({"kind": "packet_schema_mismatch", "schema": packet.get("schema")})
        items = packet.get("items")
        if not isinstance(items, list):
            errors.append({"kind": "packet_items_not_list"})
            items = []
        controls = sum(isinstance(item, dict) and item.get("control") is True for item in items)
        pending_count = sum(isinstance(item, dict) and item.get("review_decision") == "pending" for item in items)
        real_count = len(items) - controls
        expected_counts = {
            "items": len(items),
            "controls": controls,
            "real_non_control_units": real_count,
            "pending": pending_count,
        }
        for key, actual in expected_counts.items():
            if packet_descriptor.get(key) != actual:
                errors.append({"kind": "packet_count_mismatch", "field": key, "expected": packet_descriptor.get(key), "actual": actual})
        if len(items) != MIN_ITEMS:
            errors.append({"kind": "release_packet_item_floor", "minimum": MIN_ITEMS, "actual": len(items)})
        if real_count < MIN_NON_CONTROLS:
            errors.append({"kind": "release_non_control_floor", "minimum": MIN_NON_CONTROLS, "actual": real_count})
        if controls < MIN_CONTROLS:
            errors.append({"kind": "release_control_floor", "minimum": MIN_CONTROLS, "actual": controls})

    if records_hash and isinstance(records_descriptor, dict) and packet:
        if records_descriptor.get("sha256") != records_hash:
            errors.append({"kind": "records_descriptor_hash_mismatch"})
        if records_descriptor.get("packet_input_sha256") != records_hash:
            errors.append({"kind": "records_packet_input_hash_mismatch"})
        if packet.get("input_sha256") != records_hash:
            errors.append({"kind": "packet_records_hash_mismatch"})

    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        errors.append({"kind": "source_provenance_missing"})
    else:
        artifact_run_id = str(provenance.get("artifact_run_id") or "").strip()
        source_root_raw = str(provenance.get("source_root") or "").strip()
        expected_inventory = str(provenance.get("source_inventory_sha256") or "").strip().casefold()
        if not artifact_run_id:
            errors.append({"kind": "artifact_run_id_missing"})
        if provenance.get("mode") != "explicit":
            errors.append({
                "kind": "source_provenance_not_explicit",
                "mode": provenance.get("mode"),
            })
        if not source_root_raw:
            errors.append({"kind": "source_root_missing"})
        if not SHA256_RE.fullmatch(expected_inventory):
            errors.append({"kind": "source_inventory_hash_missing"})
        bound_packet_ids = {
            str(item.get("id") or item.get("unit_id") or "").strip()
            for item in packet.get("items", [])
            if isinstance(item, dict) and str(item.get("id") or item.get("unit_id") or "").strip()
        }
        if records_path and records_path.is_file() and bound_packet_ids:
            try:
                _record_count, _record_ids, full_records = _read_record_provenance(records_path)
                actual_inventory, inventory_entries, inventory_errors = _source_inventory(
                    full_records,
                    bound_packet_ids,
                    source_root=Path(source_root_raw),
                )
                errors.extend({"kind": "source_inventory_error", "error": message} for message in inventory_errors)
                if expected_inventory and actual_inventory != expected_inventory:
                    errors.append({
                        "kind": "source_inventory_hash_mismatch",
                        "expected": expected_inventory,
                        "actual": actual_inventory,
                    })
                if provenance.get("source_inventory_records") != len(inventory_entries):
                    errors.append({
                        "kind": "source_inventory_count_mismatch",
                        "expected": provenance.get("source_inventory_records"),
                        "actual": len(inventory_entries),
                    })
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append({"kind": "source_inventory_load_error", "error": str(exc)})
        source_report = provenance.get("source_report")
        if source_report is not None:
            if not isinstance(source_report, dict):
                errors.append({"kind": "source_report_descriptor_invalid"})
            else:
                source_report_path = _resolve(source_report.get("path"), base)
                if source_report_path is None or not source_report_path.is_file():
                    errors.append({"kind": "source_report_missing"})
                else:
                    actual_report_hash = sha256_file(source_report_path)
                    if source_report.get("sha256") != actual_report_hash:
                        errors.append({"kind": "source_report_hash_mismatch"})
                    try:
                        report_payload = _load(source_report_path)
                        if (
                            not isinstance(report_payload, dict)
                            or report_payload.get("schema") != "teaching-source-report-v1"
                        ):
                            errors.append({"kind": "source_report_schema_invalid"})
                        else:
                            if records_hash and report_payload.get("records_sha256") != records_hash:
                                errors.append({"kind": "source_report_records_hash_mismatch"})
                            if source_report.get("records_sha256") != report_payload.get("records_sha256"):
                                errors.append({"kind": "source_report_descriptor_records_hash_mismatch"})
                    except (OSError, json.JSONDecodeError) as exc:
                        errors.append({"kind": "source_report_invalid", "error": str(exc)})

    loaded_reports: dict[str, dict[str, Any]] = {}
    for label, report_path, descriptor, expected_schema in (
        ("preflight", preflight_path, preflight_descriptor, PREFLIGHT_SCHEMA),
        ("validation", validation_path, validation_descriptor, None),
    ):
        if not report_path or not report_path.is_file():
            continue
        try:
            report = _load(report_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"kind": "invalid_report", "report": label, "error": str(exc)})
            continue
        if not isinstance(report, dict):
            errors.append({"kind": "report_not_object", "report": label})
            continue
        loaded_reports[label] = report
        if expected_schema and report.get("schema") != expected_schema:
            errors.append({"kind": "invalid_report_schema", "report": label, "schema": report.get("schema")})
        if isinstance(descriptor, dict):
            for key in ("schema", "status", "promotion"):
                if key in descriptor and descriptor.get(key) != report.get(key):
                    errors.append({"kind": "report_descriptor_mismatch", "report": label, "field": key})
        if label == "preflight":
            if packet_hash and report.get("packet_sha256") != packet_hash:
                errors.append({"kind": "preflight_packet_hash_mismatch"})
            if records_hash and report.get("records_sha256") != records_hash:
                errors.append({"kind": "preflight_records_hash_mismatch"})
            if report.get("status") != "ok" or report.get("promotion") != "blocked":
                errors.append({"kind": "preflight_not_clean_handoff"})
        if label == "validation":
            if report.get("status") != "ok" or report.get("promotion") != "blocked":
                errors.append({"kind": "validation_not_clean_handoff"})

    review_outputs = manifest.get("review_outputs")
    if not isinstance(review_outputs, dict):
        errors.append({"kind": "missing_review_outputs"})
        review_outputs = {}
    review_presence: dict[str, str] = {}
    reviewer_ids: dict[str, str] = {}
    review_counts: dict[str, int] = {}
    review_labels: dict[str, dict[str, dict[str, Any]]] = {}
    review_metadata: dict[str, dict[str, Any]] = {}
    packet_ids = {
        str(item.get("id") or item.get("unit_id") or "").strip()
        for item in packet.get("items", [])
        if isinstance(item, dict)
    }
    packet_control_ids = {
        str(item.get("id") or item.get("unit_id") or "").strip()
        for item in packet.get("items", [])
        if isinstance(item, dict) and item.get("control") is True
    }
    for label in ("reviewer_a", "reviewer_b", "agreement"):
        descriptor = review_outputs.get(label)
        review_path, _ = _check_file(
            label=label,
            descriptor=descriptor,
            base_dir=base,
            errors=errors,
            pending=pending,
            missing_is_error=False,
        )
        review_presence[label] = "present" if review_path and review_path.is_file() else "pending"
        if review_path and review_path.is_file() and label in {"reviewer_a", "reviewer_b"}:
            try:
                loaded_metadata = _load(review_path)
                if isinstance(loaded_metadata, dict):
                    review_metadata[label] = loaded_metadata
            except (OSError, json.JSONDecodeError):
                pass
            reviewer_id, review_count, labels = _validate_review_payload(
                label=label,
                path=review_path,
                expected_packet_hash=packet_hash,
                expected_records_hash=records_hash,
                expected_ids=packet_ids or None,
                errors=errors,
            )
            if reviewer_id:
                reviewer_ids[label] = reviewer_id
            review_counts[label] = review_count
            review_labels[label] = labels
    if "reviewer_a" in review_metadata and "reviewer_b" in review_metadata:
        errors.extend(
            validate_review_pair(
                review_metadata["reviewer_a"],
                review_metadata["reviewer_b"],
                packet_sha256=packet_hash,
                require_human=True,
            )
        )
    control_gold_descriptor = review_outputs.get("control_gold")
    control_gold_path, control_gold_hash = _check_file(
        label="control_gold",
        descriptor=control_gold_descriptor,
        base_dir=base,
        errors=errors,
        pending=pending,
        missing_is_error=False,
    )
    review_presence["control_gold"] = (
        "present" if control_gold_path and control_gold_path.is_file() else "pending"
    )
    control_gold_valid = False
    control_gold_labels: dict[str, dict[str, Any]] = {}
    if control_gold_path and control_gold_path.is_file():
        control_gold_valid, control_gold_labels = _validate_control_gold_payload(
            path=control_gold_path,
            expected_packet_hash=packet_hash,
            expected_records_hash=records_hash,
            expected_control_ids=packet_control_ids,
            reviewer_metadata=tuple(review_metadata.values()),
            errors=errors,
        )
        if control_gold_valid:
            control_mismatch = False
            for label in ("reviewer_a", "reviewer_b"):
                if review_presence.get(label) != "present":
                    continue
                for record_id, expected in control_gold_labels.items():
                    actual = review_labels.get(label, {}).get(record_id)
                    # Reviewer entries carry session metadata (reviewer and
                    # reviewed_at); control-gold entries intentionally carry
                    # only the semantic decision and rubric dimensions.
                    # Compare that canonical semantic subset instead of the
                    # full dictionaries, otherwise every valid control is
                    # reported as a mismatch during handoff validation.
                    actual_canonical = (
                        {
                            "decision": actual.get("decision"),
                            "dimensions": actual.get("dimensions"),
                        }
                        if isinstance(actual, dict)
                        else None
                    )
                    if not actual_canonical or actual_canonical != expected:
                        errors.append({
                            "kind": "control_label_mismatch",
                            "reviewer": label,
                            "control": record_id,
                        })
                        control_mismatch = True
            if control_mismatch:
                control_gold_valid = False
    if (
        reviewer_ids.get("reviewer_a")
        and reviewer_ids.get("reviewer_b")
        and reviewer_ids["reviewer_a"] == reviewer_ids["reviewer_b"]
    ):
        errors.append({
            "kind": "reviewer_identity_not_independent",
            "reviewer": reviewer_ids.get("reviewer_a"),
        })
    adjudication_descriptor = review_outputs.get("adjudication")
    adjudication_path, _ = _check_file(
        label="adjudication",
        descriptor=adjudication_descriptor,
        base_dir=base,
        errors=errors,
        pending=pending,
        missing_is_error=False,
    )
    review_presence["adjudication"] = "present" if adjudication_path and adjudication_path.is_file() else "pending_if_disagreement"
    if adjudication_path and adjudication_path.is_file():
        try:
            loaded_adjudication_metadata = _load(adjudication_path)
            if isinstance(loaded_adjudication_metadata, dict):
                review_metadata["adjudication"] = loaded_adjudication_metadata
        except (OSError, json.JSONDecodeError):
            pass
        adjudicator_id, _, _adjudication_labels = _validate_review_payload(
            label="adjudication",
            path=adjudication_path,
            expected_packet_hash=packet_hash,
            expected_records_hash=records_hash,
            expected_ids=None,
            errors=errors,
        )
        if adjudicator_id in set(reviewer_ids.values()):
            errors.append({
                "kind": "adjudicator_identity_not_independent",
                "reviewer": adjudicator_id,
            })
        adjudication_metadata = review_metadata.get("adjudication")
        if isinstance(adjudication_metadata, dict):
            for label in ("reviewer_a", "reviewer_b"):
                reviewer_metadata = review_metadata.get(label)
                if isinstance(reviewer_metadata, dict):
                    errors.extend(
                        validate_review_pair(
                            reviewer_metadata,
                            adjudication_metadata,
                            packet_sha256=packet_hash,
                            require_human=True,
                        )
                    )
            if control_gold_path and control_gold_valid:
                control_gold_provenance_errors = validate_control_gold_metadata(
                    _load(control_gold_path),
                    expected_packet_sha256=packet_hash,
                    expected_records_sha256=records_hash,
                    reviewer_metadata=tuple(review_metadata.values()),
                    require_human=True,
                )
                errors.extend(control_gold_provenance_errors)
                if control_gold_provenance_errors:
                    control_gold_valid = False

    agreement_path = _resolve(
        review_outputs.get("agreement", {}).get("path") if isinstance(review_outputs.get("agreement"), dict) else None,
        base,
    )
    reviewer_a_path = _resolve(
        review_outputs.get("reviewer_a", {}).get("path") if isinstance(review_outputs.get("reviewer_a"), dict) else None,
        base,
    )
    reviewer_b_path = _resolve(
        review_outputs.get("reviewer_b", {}).get("path") if isinstance(review_outputs.get("reviewer_b"), dict) else None,
        base,
    )
    human_gate = "blocked"
    if (
        all(review_presence[label] == "present" for label in ("reviewer_a", "reviewer_b", "agreement"))
        and agreement_path
    ):
        try:
            agreement = _load(agreement_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"kind": "invalid_agreement", "error": str(exc)})
        else:
            if isinstance(agreement, dict) and agreement.get("human_gate") == "pass" and agreement.get("status") == "pass":
                agreement_valid = _validate_agreement_payload(
                    agreement=agreement,
                    expected_packet_hash=packet_hash,
                    expected_item_count=len(packet_ids),
                    expected_control_count=len(packet_control_ids),
                    errors=errors,
                )
                if reviewer_a_path and reviewer_b_path:
                    recomputed = _recompute_agreement(
                        reviewer_a_path=reviewer_a_path,
                        reviewer_b_path=reviewer_b_path,
                        adjudication_path=adjudication_path if adjudication_path and adjudication_path.is_file() else None,
                        packet_ids=packet_ids,
                        control_ids=packet_control_ids,
                    )
                    if recomputed.get("status") != "pass":
                        errors.append({
                            "kind": "agreement_recomputed_not_pass",
                            "status": recomputed.get("status"),
                            "errors": recomputed.get("errors", [])[:20],
                        })
                        agreement_valid = False
                    else:
                        reported_criteria = agreement.get("criteria")
                        computed_criteria = recomputed.get("criteria")
                        if isinstance(reported_criteria, dict) and isinstance(computed_criteria, dict):
                            for criterion, expected in computed_criteria.items():
                                if reported_criteria.get(criterion) != expected:
                                    errors.append({
                                        "kind": "agreement_criterion_mismatch",
                                        "criterion": criterion,
                                    })
                                    agreement_valid = False
                        reported_metrics = agreement.get("metrics")
                        computed_metrics = recomputed.get("metrics")
                        for metric in (
                            "comparable_items",
                            "control_items",
                            "non_control_items",
                            "decision_cohen_kappa",
                            "decision_disagreements",
                            "unresolved_disagreements",
                            "dimension_disagreements",
                            "unresolved_dimension_disagreements",
                            "incomplete_dimension_items",
                        ):
                            if (
                                isinstance(reported_metrics, dict)
                                and isinstance(computed_metrics, dict)
                                and reported_metrics.get(metric) != computed_metrics.get(metric)
                            ):
                                errors.append({"kind": "agreement_metric_mismatch", "metric": metric})
                                agreement_valid = False
                        if isinstance(reported_metrics, dict) and isinstance(computed_metrics, dict):
                            reported_dimensions = reported_metrics.get("dimension_agreement")
                            computed_dimensions = computed_metrics.get("dimension_agreement")
                            if isinstance(reported_dimensions, dict) and isinstance(computed_dimensions, dict):
                                for dimension in REVIEW_DIMENSIONS:
                                    reported_dimension = reported_dimensions.get(dimension)
                                    computed_dimension = computed_dimensions.get(dimension)
                                    if not isinstance(reported_dimension, dict) or not isinstance(computed_dimension, dict):
                                        errors.append({
                                            "kind": "agreement_dimension_metric_mismatch",
                                            "dimension": dimension,
                                        })
                                        agreement_valid = False
                                        continue
                                    for metric in ("cohen_kappa", "disagreements", "comparable_items"):
                                        if reported_dimension.get(metric) != computed_dimension.get(metric):
                                            errors.append({
                                                "kind": "agreement_dimension_metric_mismatch",
                                                "dimension": dimension,
                                                "metric": metric,
                                            })
                                            agreement_valid = False
                if not control_gold_valid:
                    errors.append({"kind": "control_gold_required_for_human_gate"})
                elif agreement_valid:
                    human_gate = "pass"
                metadata = agreement.get("reviewer_metadata")
                if not isinstance(metadata, dict):
                    errors.append({"kind": "agreement_reviewer_metadata_missing"})
                    human_gate = "blocked"
                else:
                    for label in ("a", "b"):
                        entry = metadata.get(label)
                        if not isinstance(entry, dict):
                            errors.append({"kind": "agreement_reviewer_metadata_missing", "reviewer": label})
                            human_gate = "blocked"
                            continue
                        actual_review_metadata = review_metadata.get(f"reviewer_{label}")
                        if entry.get("reviewer") != reviewer_ids.get(f"reviewer_{label}"):
                            errors.append({"kind": "agreement_reviewer_identity_mismatch", "reviewer": label})
                            human_gate = "blocked"
                        if entry.get("reviewer_kind") != "human_independent":
                            errors.append({"kind": "agreement_reviewer_not_human", "reviewer": label})
                            human_gate = "blocked"
                        if records_hash and entry.get("records_sha256") != records_hash:
                            errors.append({"kind": "agreement_records_hash_mismatch", "reviewer": label})
                            human_gate = "blocked"
                        if review_counts.get(f"reviewer_{label}") != len(packet_ids):
                            errors.append({"kind": "review_incomplete", "reviewer": label})
                            human_gate = "blocked"
                        if isinstance(actual_review_metadata, dict):
                            for field in (
                                "packet_sha256",
                                "records_sha256",
                                "evidence_mode",
                                "reviewer_kind",
                                "role",
                                "rubric_version",
                                "review_attestation_version",
                                "review_session_id",
                                "review_started_at",
                                "review_attestation_sha256",
                                "review_content_sha256",
                            ):
                                if entry.get(field) != actual_review_metadata.get(field):
                                    errors.append({
                                        "kind": "agreement_reviewer_metadata_mismatch",
                                        "reviewer": label,
                                        "field": field,
                                    })
                                    human_gate = "blocked"
                    if packet_hash and agreement.get("packet_sha256") != packet_hash:
                        errors.append({"kind": "agreement_packet_hash_mismatch"})
                        human_gate = "blocked"
            else:
                errors.append({"kind": "agreement_does_not_pass_human_gate"})

    if errors:
        human_gate = "blocked"

    report = {
        "schema": "teaching-unit-review-handoff-validation-v1",
        "input": str(path),
        "manifest_sha256": manifest_hash,
        "source_commit": source_commit if SOURCE_COMMIT_RE.fullmatch(source_commit) else None,
        "status": "ok" if not errors else "invalid",
        "human_gate": human_gate,
        "promotion": "blocked",
        "artifact_hashes": {
            "packet": packet_hash,
            "records": records_hash,
            "preflight": preflight_hash,
            "validation": validation_hash,
            "control_gold": control_gold_hash,
        },
        "review_outputs": review_presence,
        "pending": sorted(set(pending)),
        "errors": errors[:100],
        "reports_loaded": sorted(loaded_reports),
        "source_provenance": provenance if isinstance(provenance, dict) else None,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--base-dir",
        type=Path,
        help="Base directory for relative artifact paths (default: manifest directory)",
    )
    parser.add_argument(
        "--require-human-gate",
        action="store_true",
        help="Return 2 unless the separate agreement report proves human_gate=pass",
    )
    args = parser.parse_args(argv)
    report = validate_manifest(args.manifest, base_dir=args.base_dir)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": report["status"],
                "human_gate": report["human_gate"],
                "promotion": report["promotion"],
                "pending": report["pending"],
            },
            ensure_ascii=False,
        )
    )
    if report["status"] != "ok":
        return 2
    if args.require_human_gate and report["human_gate"] != "pass":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
