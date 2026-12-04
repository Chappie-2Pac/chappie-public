#!/usr/bin/env python3
"""Promote only a completed, independently reviewed teaching-unit packet.

This is the missing bridge between review evidence and a training dataset.  It
is deliberately stricter than the diagnostics-only agreement report:

* both primary reviews must be bound to the exact packet and full JSONL;
* both identities and an optional adjudicator must be marked independent;
* a separately authored control-gold file must label every packet control;
* every packet item must be complete and every disagreement adjudicated;
* units with deterministic quality/provenance flags cannot be promoted; and
* the output contains only canonical accepted units.

Automated LLM reviews are useful diagnostics but cannot satisfy this gate.
The command writes a report on failure and never overwrites an existing output
with an unreviewed or partial dataset.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.evaluate_review_agreement import evaluate, load_reviews
from scripts.llm_review_teaching_packet import ReviewDataError, _full_evidence, _load_full_records
from scripts.review_provenance import (
    validate_control_gold_metadata,
    validate_review_content,
    validate_review_entries,
    validate_review_pair,
    validate_review_session,
)


SCHEMA = "teaching-unit-review-v1"
REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
CONTROL_SCHEMA = "teaching-unit-control-gold-v1"
MIN_PROMOTION_ITEMS = 220
MIN_PROMOTION_CONTROLS = 20
MIN_PROMOTION_NON_CONTROLS = 200
MIN_PROMOTION_ACCEPTED_NON_CONTROLS = 200
MIN_PROMOTION_KAPPA = 0.8


def _read_packet(path: Path) -> tuple[dict[str, Any], str, set[str], set[str]]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_json_keys)
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise ValueError(f"packet must use schema {SCHEMA}")
    items = payload.get("items")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("packet must contain an items list of objects")
    ids = [str(item.get("id") or item.get("unit_id") or "").strip() for item in items]
    if any(not item_id for item_id in ids) or len(set(ids)) != len(ids):
        raise ValueError("packet contains missing or duplicate ids")
    controls = {
        str(item.get("id") or item.get("unit_id") or "").strip()
        for item in items
        if item.get("control") is True
    }
    return payload, digest, set(ids), controls


def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _same_path(left: Path, right: Path) -> bool:
    return left.resolve() == right.resolve()


def _path_safety_errors(
    *,
    records_path: Path,
    packet_path: Path,
    review_a_path: Path,
    review_b_path: Path,
    adjudication_path: Path | None,
    control_gold_path: Path | None,
    output_path: Path,
    report_path: Path,
) -> list[dict[str, Any]]:
    inputs = [records_path, packet_path, review_a_path, review_b_path]
    if adjudication_path:
        inputs.append(adjudication_path)
    if control_gold_path:
        inputs.append(control_gold_path)
    errors: list[dict[str, Any]] = []
    if _same_path(output_path, report_path):
        errors.append({"kind": "output_report_path_collision"})
    if any(_same_path(output_path, path) for path in inputs):
        errors.append({"kind": "output_input_path_collision"})
    if any(_same_path(report_path, path) for path in inputs):
        errors.append({"kind": "report_input_path_collision"})
    return errors


def _read_control_gold(
    path: Path,
    *,
    packet_sha256: str,
    records_sha256: str,
    expected_ids: set[str],
) -> tuple[dict[str, dict[str, Any]], str, dict[str, Any]]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_json_keys)
    if not isinstance(payload, dict) or payload.get("schema") != CONTROL_SCHEMA:
        raise ValueError(f"control gold must use schema {CONTROL_SCHEMA}")
    provenance_errors = validate_control_gold_metadata(
        payload,
        expected_packet_sha256=packet_sha256,
        expected_records_sha256=records_sha256,
        require_human=True,
    )
    if provenance_errors:
        raise ValueError(
            "control gold provenance is incomplete: "
            + ", ".join(str(error.get("kind")) for error in provenance_errors)
        )
    if payload.get("packet_sha256") != packet_sha256:
        raise ValueError("control gold is bound to a different packet")
    if payload.get("records_sha256") != records_sha256:
        raise ValueError("control gold is bound to a different records file")
    controls = payload.get("controls")
    if not isinstance(controls, dict):
        raise ValueError("control gold must contain a controls object")
    if set(controls) != expected_ids:
        raise ValueError("control gold ids must exactly match packet control ids")
    normalized: dict[str, dict[str, Any]] = {}
    for record_id, raw_control in controls.items():
        if not isinstance(raw_control, dict):
            raise ValueError(f"control gold entry is not an object: {record_id}")
        decision = str(raw_control.get("decision") or "").strip().casefold()
        dimensions_raw = raw_control.get("dimensions")
        if decision not in {"accept", "reject"} or not isinstance(dimensions_raw, dict):
            raise ValueError(f"control gold entry is incomplete: {record_id}")
        dimensions = {
            name: str(dimensions_raw.get(name) or "").strip().casefold()
            for name in REVIEW_DIMENSIONS
        }
        if any(value not in {"pass", "fail"} for value in dimensions.values()):
            raise ValueError(f"control gold dimensions are incomplete: {record_id}")
        if decision == "accept" and any(value != "pass" for value in dimensions.values()):
            raise ValueError(f"accepted control has failed dimension: {record_id}")
        if decision == "reject" and not any(value == "fail" for value in dimensions.values()):
            raise ValueError(f"rejected control has no failed dimension: {record_id}")
        normalized[str(record_id)] = {"decision": decision, "dimensions": dimensions}
    return normalized, digest, payload


def _control_errors(
    controls: dict[str, dict[str, Any]],
    reviewer_a: dict[str, dict[str, Any]],
    reviewer_b: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    exact_a = 0
    exact_b = 0
    for record_id, expected in controls.items():
        for label, reviews in (("a", reviewer_a), ("b", reviewer_b)):
            actual = reviews.get(record_id)
            matches = bool(
                actual
                and actual.get("decision") == expected["decision"]
                and actual.get("dimensions") == expected["dimensions"]
            )
            if matches:
                if label == "a":
                    exact_a += 1
                else:
                    exact_b += 1
            else:
                errors.append({
                    "kind": "control_label_mismatch",
                    "control": record_id,
                    "reviewer": label,
                    "expected": expected,
                    "actual": actual,
                })
    total = len(controls)
    return errors, {
        "expected": total,
        "reviewer_a_exact": exact_a,
        "reviewer_b_exact": exact_b,
        "both_exact": sum(
            reviewer_a.get(record_id, {}).get("decision") == expected["decision"]
            and reviewer_b.get(record_id, {}).get("decision") == expected["decision"]
            and reviewer_a.get(record_id, {}).get("dimensions") == expected["dimensions"]
            and reviewer_b.get(record_id, {}).get("dimensions") == expected["dimensions"]
            for record_id, expected in controls.items()
        ),
        "reviewer_a_accuracy": exact_a / total if total else None,
        "reviewer_b_accuracy": exact_b / total if total else None,
    }


def _metadata_errors(
    metadata: dict[str, Any],
    *,
    label: str,
    packet_sha256: str,
    records_sha256: str,
    reviewer_names: set[str],
    require_role: str | None = None,
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    errors.extend(
        validate_review_session(
            metadata,
            label=label,
            expected_packet_sha256=packet_sha256,
        )
    )
    if metadata.get("schema") != SCHEMA:
        errors.append({"kind": "invalid_reviewer_schema", "reviewer": label})
    reviewer = str(metadata.get("reviewer") or "").strip()
    if not reviewer:
        errors.append({"kind": "missing_reviewer_identity", "reviewer": label})
    elif reviewer in reviewer_names:
        errors.append({"kind": "reviewer_identity_not_independent", "reviewer": reviewer})
    if metadata.get("reviewer_kind") != "human_independent":
        errors.append({
            "kind": "reviewer_not_human_independent",
            "reviewer": label,
            "reviewer_kind": metadata.get("reviewer_kind"),
        })
    if require_role and metadata.get("role") != require_role:
        errors.append({
            "kind": "reviewer_role_mismatch",
            "reviewer": label,
            "expected": require_role,
            "actual": metadata.get("role"),
        })
    if metadata.get("packet_sha256") != packet_sha256:
        errors.append({
            "kind": "packet_hash_mismatch",
            "reviewer": label,
            "expected": packet_sha256,
            "actual": metadata.get("packet_sha256"),
        })
    if metadata.get("records_sha256") != records_sha256:
        errors.append({
            "kind": "records_hash_mismatch",
            "reviewer": label,
            "expected": records_sha256,
            "actual": metadata.get("records_sha256"),
        })
    if metadata.get("evidence_mode") != "full_jsonl_record":
        errors.append({
            "kind": "review_evidence_not_full",
            "reviewer": label,
            "evidence_mode": metadata.get("evidence_mode"),
        })
    return errors


def _deterministic_issues(
    record: dict[str, Any],
    *,
    source_hash_cache: dict[str, str] | None = None,
) -> list[str]:
    issues: list[str] = []
    if record.get("quality_status") != "accepted":
        issues.append("quality_status_not_accepted")
    raw_quality_flags = record.get("quality_flags")
    if not isinstance(raw_quality_flags, list):
        issues.append("malformed_quality_flags")
        raw_quality_flags = []
    flags = [str(flag) for flag in raw_quality_flags if flag]
    issues.extend(flag for flag in flags if not flag.startswith("info_"))
    raw_provenance_flags = record.get("provenance_flags")
    if not isinstance(raw_provenance_flags, list):
        issues.append("malformed_provenance_flags")
        raw_provenance_flags = []
    issues.extend(str(flag) for flag in raw_provenance_flags if flag)
    provenance_status = str(record.get("provenance_status") or "").strip().casefold()
    if provenance_status != "verified":
        issues.append("provenance_status_not_verified")
    if str(record.get("decision") or "").strip().casefold() in {"drop", "reject", "rejected"}:
        issues.append("existing_reject_decision")
    if record.get("output_truncated") is True:
        issues.append("output_truncated")
    if record.get("input_boundary_safe") is False:
        issues.append("input_boundary_unsafe")
    if record.get("output_boundary_safe") is False:
        issues.append("output_boundary_unsafe")
    for field in ("unit_id", "source_id", "source_file", "source_path", "source_sha256", "citation"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            issues.append(f"missing_{field}")
    source_hash = record.get("source_sha256")
    if not isinstance(source_hash, str) or not SHA256_RE.fullmatch(source_hash.strip()):
        issues.append("invalid_source_sha256")
    source_path = record.get("source_path")
    if isinstance(source_path, str) and source_path.strip() and isinstance(source_hash, str):
        local_source = Path(source_path)
        if local_source.is_file():
            cache = source_hash_cache if source_hash_cache is not None else {}
            cache_key = str(local_source.resolve())
            try:
                actual_hash = cache.get(cache_key)
                if actual_hash is None:
                    actual_hash = hashlib.sha256(local_source.read_bytes()).hexdigest()
                    cache[cache_key] = actual_hash
                if actual_hash.casefold() != source_hash.strip().casefold():
                    issues.append("source_hash_mismatch")
            except OSError:
                issues.append("source_file_unreadable")
        else:
            issues.append("source_file_missing")
    output_value = next(
        (record.get(field) for field in ("output", "unit_output", "text") if record.get(field) not in (None, "")),
        None,
    )
    if not isinstance(output_value, str):
        issues.append("output_not_string")
    return list(dict.fromkeys(issues))


def _canonical_review(
    record: dict[str, Any],
    left: dict[str, Any],
    right: dict[str, Any],
    adjudication: dict[str, Any] | None,
    *,
    reviewer_a: str,
    reviewer_b: str,
    adjudicator: str | None,
) -> dict[str, Any]:
    had_disagreement = left.get("decision") != right.get("decision") or any(
        left["dimensions"].get(name) != right["dimensions"].get(name)
        for name in REVIEW_DIMENSIONS
    )
    dimensions: dict[str, str] = {}
    for name in REVIEW_DIMENSIONS:
        if left["dimensions"].get(name) == right["dimensions"].get(name):
            dimensions[name] = left["dimensions"][name]
        else:
            dimensions[name] = str((adjudication or {}).get("dimensions", {}).get(name) or "")
    decision_a = left.get("decision")
    decision_b = right.get("decision")
    decision = decision_a if decision_a == decision_b else str((adjudication or {}).get("decision") or "")
    if decision not in {"accept", "reject"} or any(
        dimensions.get(name) not in {"pass", "fail"} for name in REVIEW_DIMENSIONS
    ):
        raise ValueError(f"incomplete canonical review for {record.get('unit_id')}")
    if decision == "accept" and any(value != "pass" for value in dimensions.values()):
        raise ValueError(f"accepted review has failed dimension for {record.get('unit_id')}")
    if decision == "reject" and not any(value == "fail" for value in dimensions.values()):
        raise ValueError(f"rejected review has no failed dimension for {record.get('unit_id')}")
    promoted = dict(record)
    promoted.update(
        {
            "decision": "keep" if decision == "accept" else "reject",
            "review_decision": "retain" if decision == "accept" else "reject",
            "review_dimensions": dimensions,
            "semantic_review_status": (
                "human_two_reviewer_adjudicated"
                if had_disagreement
                else "human_two_reviewer_agreed"
            ),
            "approval_basis": "independent_human_review",
            "reviewer_a": reviewer_a,
            "reviewer_b": reviewer_b,
            "adjudicator": adjudicator,
        }
    )
    return promoted


def promote(
    *,
    records_path: Path,
    packet_path: Path,
    review_a_path: Path,
    review_b_path: Path,
    output_path: Path,
    report_path: Path,
    adjudication_path: Path | None = None,
    control_gold_path: Path | None = None,
    min_items: int = MIN_PROMOTION_ITEMS,
    min_controls: int = MIN_PROMOTION_CONTROLS,
    min_non_controls: int = MIN_PROMOTION_NON_CONTROLS,
    min_kappa: float = MIN_PROMOTION_KAPPA,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema": "teaching-unit-promotion-v1",
        "status": "blocked",
        "promotion": "blocked",
        "output": str(output_path),
        "counts": {
            "packet": 0,
            "records": 0,
            "accepted": 0,
            "accepted_non_controls": 0,
            "rejected": 0,
        },
        "errors": [],
    }
    unsafe_report_target = any(
        _same_path(report_path, candidate)
        for candidate in (
            records_path,
            packet_path,
            review_a_path,
            review_b_path,
            adjudication_path,
            control_gold_path,
            output_path,
        )
        if candidate is not None
    )
    try:
        report["errors"].extend(
            _path_safety_errors(
                records_path=records_path,
                packet_path=packet_path,
                review_a_path=review_a_path,
                review_b_path=review_b_path,
                adjudication_path=adjudication_path,
                control_gold_path=control_gold_path,
                output_path=output_path,
                report_path=report_path,
            )
        )
        if report["errors"]:
            return report
        if min_items < MIN_PROMOTION_ITEMS:
            report["errors"].append({
                "kind": "release_minimum_items_override",
                "minimum": MIN_PROMOTION_ITEMS,
                "requested": min_items,
            })
        if min_controls < MIN_PROMOTION_CONTROLS:
            report["errors"].append({
                "kind": "release_minimum_controls_override",
                "minimum": MIN_PROMOTION_CONTROLS,
                "requested": min_controls,
            })
        if min_non_controls < MIN_PROMOTION_NON_CONTROLS:
            report["errors"].append({
                "kind": "release_minimum_non_controls_override",
                "minimum": MIN_PROMOTION_NON_CONTROLS,
                "requested": min_non_controls,
            })
        if min_non_controls < MIN_PROMOTION_ACCEPTED_NON_CONTROLS:
            report["errors"].append({
                "kind": "release_minimum_accepted_non_controls_override",
                "minimum": MIN_PROMOTION_ACCEPTED_NON_CONTROLS,
                "requested": min_non_controls,
            })
        if min_kappa < MIN_PROMOTION_KAPPA:
            report["errors"].append({
                "kind": "release_minimum_kappa_override",
                "minimum": MIN_PROMOTION_KAPPA,
                "requested": min_kappa,
            })
        if report["errors"]:
            return report
        if control_gold_path is None:
            report["errors"].append({"kind": "control_gold_required"})
            return report
        packet, packet_sha256, expected_ids, expected_controls = _read_packet(packet_path)
        report["packet_sha256"] = packet_sha256
        records, records_sha256 = _load_full_records(records_path, expected_ids)
        report["records_sha256"] = records_sha256
        report["counts"]["packet"] = len(expected_ids)
        report["counts"]["records"] = len(records)
        missing_records = sorted(expected_ids - set(records))
        if missing_records:
            report["errors"].append({"kind": "full_records_missing_ids", "ids": missing_records[:100]})
        if packet.get("input_sha256") != records_sha256:
            report["errors"].append({"kind": "records_packet_hash_mismatch"})
        controls, control_gold_sha256, control_gold_payload = _read_control_gold(
            control_gold_path,
            packet_sha256=packet_sha256,
            records_sha256=records_sha256,
            expected_ids=expected_controls,
        )
        report["control_gold_sha256"] = control_gold_sha256
        for item in packet.get("items", []):
            record_id = str(item.get("id") or item.get("unit_id") or "").strip()
            if record_id in records:
                try:
                    _full_evidence(item, records[record_id])
                except ReviewDataError as exc:
                    report["errors"].append({"kind": "full_record_evidence_error", "id": record_id, "error": str(exc)})

        reviews_a, errors_a, metadata_a = load_reviews(review_a_path)
        reviews_b, errors_b, metadata_b = load_reviews(review_b_path)
        reviewer_a = str(metadata_a.get("reviewer") or "").strip()
        reviewer_b = str(metadata_b.get("reviewer") or "").strip()
        names = {reviewer_a, reviewer_b} - {""}
        report["errors"].extend(dict(error, reviewer="a") for error in errors_a)
        report["errors"].extend(dict(error, reviewer="b") for error in errors_b)
        report["errors"].extend(_metadata_errors(
            metadata_a,
            label="a",
            packet_sha256=packet_sha256,
            records_sha256=records_sha256,
            reviewer_names=set(),
            require_role="review",
        ))
        report["errors"].extend(
            validate_review_pair(
                metadata_a,
                metadata_b,
                packet_sha256=packet_sha256,
                require_human=True,
            )
        )
        report["errors"].extend(
            validate_review_entries(reviews_a, reviewer=reviewer_a, label="a")
        )
        report["errors"].extend(
            validate_review_entries(reviews_b, reviewer=reviewer_b, label="b")
        )
        report["errors"].extend(validate_review_content(metadata_a, reviews_a, label="a"))
        report["errors"].extend(validate_review_content(metadata_b, reviews_b, label="b"))
        report["errors"].extend(
            validate_control_gold_metadata(
                control_gold_payload,
                expected_packet_sha256=packet_sha256,
                expected_records_sha256=records_sha256,
                reviewer_metadata=(metadata_a, metadata_b),
                require_human=True,
            )
        )
        report["errors"].extend(_metadata_errors(
            metadata_b,
            label="b",
            packet_sha256=packet_sha256,
            records_sha256=records_sha256,
            reviewer_names={reviewer_a} - {""},
            require_role="review",
        ))
        adjudication: dict[str, dict[str, Any]] | None = None
        metadata_c: dict[str, Any] = {}
        adjudicator = None
        if adjudication_path:
            adjudication, errors_c, metadata_c = load_reviews(adjudication_path)
            adjudicator = str(metadata_c.get("reviewer") or "").strip() or None
            report["errors"].extend(dict(error, reviewer="adjudication") for error in errors_c)
            report["errors"].extend(_metadata_errors(
                metadata_c,
                label="adjudication",
                packet_sha256=packet_sha256,
                records_sha256=records_sha256,
                reviewer_names=names,
                require_role="adjudicator",
            ))
            report["errors"].extend(
                validate_review_entries(adjudication or {}, reviewer=adjudicator or "", label="adjudication")
            )
            report["errors"].extend(
                validate_review_content(metadata_c, adjudication or {}, label="adjudication")
            )
            report["errors"].extend(
                validate_review_pair(
                    metadata_a,
                    metadata_c,
                    packet_sha256=packet_sha256,
                    require_human=True,
                )
            )
            report["errors"].extend(
                validate_review_pair(
                    metadata_b,
                    metadata_c,
                    packet_sha256=packet_sha256,
                    require_human=True,
                )
            )
            report["errors"].extend(
                validate_control_gold_metadata(
                    control_gold_payload,
                    expected_packet_sha256=packet_sha256,
                    expected_records_sha256=records_sha256,
                    reviewer_metadata=(metadata_a, metadata_b, metadata_c),
                    require_human=True,
                )
            )

        agreement = evaluate(
            reviews_a,
            reviews_b,
            errors_a=errors_a,
            errors_b=errors_b,
            adjudication=adjudication,
            expected_ids=expected_ids,
            expected_control_ids=expected_controls,
            min_items=min_items,
            min_controls=min_controls,
            min_non_controls=min_non_controls,
            min_kappa=min_kappa,
            require_full_evidence=True,
        )
        report["agreement"] = agreement
        report["errors"].extend(agreement.get("errors", []))
        control_errors, control_metrics = _control_errors(controls, reviews_a, reviews_b)
        report["control_metrics"] = control_metrics
        report["errors"].extend(control_errors)
        if report["errors"] or agreement.get("status") != "pass":
            report["status"] = "blocked"
            report["promotion"] = "blocked"
            return report

        accepted: list[dict[str, Any]] = []
        rejected = 0
        accepted_non_controls = 0
        output_seen: set[str] = set()
        source_hash_cache: dict[str, str] = {}
        for record_id in sorted(expected_ids):
            left = reviews_a[record_id]
            right = reviews_b[record_id]
            canonical = _canonical_review(
                records[record_id],
                left,
                right,
                (adjudication or {}).get(record_id),
                reviewer_a=reviewer_a,
                reviewer_b=reviewer_b,
                adjudicator=adjudicator,
            )
            if canonical["review_decision"] == "reject":
                rejected += 1
                continue
            issues = _deterministic_issues(canonical, source_hash_cache=source_hash_cache)
            output_value = canonical.get("output")
            normalized_output = output_value.casefold().strip() if isinstance(output_value, str) else ""
            if issues:
                report["errors"].append({"kind": "accepted_unit_has_deterministic_issues", "id": record_id, "issues": issues})
            if not normalized_output:
                report["errors"].append({"kind": "accepted_unit_missing_output", "id": record_id})
            elif normalized_output in output_seen:
                report["errors"].append({"kind": "accepted_unit_duplicate_output", "id": record_id})
            output_seen.add(normalized_output)
            accepted.append(canonical)
            if record_id not in expected_controls:
                accepted_non_controls += 1
        if report["errors"]:
            report["status"] = "blocked"
            report["promotion"] = "blocked"
            report["counts"].update({
                "accepted": len(accepted),
                "accepted_non_controls": accepted_non_controls,
                "rejected": rejected,
            })
            return report
        if accepted_non_controls < MIN_PROMOTION_ACCEPTED_NON_CONTROLS:
            report["errors"].append({
                "kind": "accepted_non_control_floor_not_met",
                "minimum": MIN_PROMOTION_ACCEPTED_NON_CONTROLS,
                "actual": accepted_non_controls,
            })
            report["counts"].update({
                "accepted": len(accepted),
                "accepted_non_controls": accepted_non_controls,
                "rejected": rejected,
            })
            return report
        if not accepted:
            report["errors"].append({"kind": "no_accepted_units"})
            report["counts"].update({
                "accepted": 0,
                "accepted_non_controls": 0,
                "rejected": rejected,
            })
            return report
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_output: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=output_path.parent,
                prefix=f".{output_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_output = Path(handle.name)
                for record in accepted:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_output, output_path)
            temporary_output = None
        finally:
            if temporary_output is not None:
                temporary_output.unlink(missing_ok=True)
        report["status"] = "pass"
        report["promotion"] = "eligible_for_training"
        report["counts"].update({
            "accepted": len(accepted),
            "accepted_non_controls": accepted_non_controls,
            "rejected": rejected,
        })
        return report
    except (OSError, ValueError, json.JSONDecodeError, ReviewDataError) as exc:
        report["errors"].append({"kind": "promotion_error", "error": str(exc)})
        return report
    finally:
        if not unsafe_report_target:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--review-a", type=Path, required=True)
    parser.add_argument("--review-b", type=Path, required=True)
    parser.add_argument("--adjudication", type=Path)
    parser.add_argument(
        "--control-gold",
        type=Path,
        required=True,
        help="Independent, hidden control labels bound to this packet and records file",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--min-items", type=int, default=MIN_PROMOTION_ITEMS)
    parser.add_argument("--min-controls", type=int, default=MIN_PROMOTION_CONTROLS)
    parser.add_argument("--min-non-controls", type=int, default=MIN_PROMOTION_NON_CONTROLS)
    parser.add_argument("--min-kappa", type=float, default=0.8)
    args = parser.parse_args(argv)
    if (
        args.min_items < MIN_PROMOTION_ITEMS
        or args.min_controls < MIN_PROMOTION_CONTROLS
        or args.min_non_controls < MIN_PROMOTION_NON_CONTROLS
        or args.min_non_controls < MIN_PROMOTION_ACCEPTED_NON_CONTROLS
        or args.min_kappa < MIN_PROMOTION_KAPPA
        or args.min_kappa > 1.0
    ):
        parser.error(
            "release gate thresholds cannot be lowered below "
            f"{MIN_PROMOTION_ITEMS} items ({MIN_PROMOTION_NON_CONTROLS} reviewed and "
            f"{MIN_PROMOTION_ACCEPTED_NON_CONTROLS} accepted non-controls), "
            f"{MIN_PROMOTION_CONTROLS} controls, "
            f"and kappa {MIN_PROMOTION_KAPPA:.2f}"
        )
    report = promote(
        records_path=args.records,
        packet_path=args.packet,
        review_a_path=args.review_a,
        review_b_path=args.review_b,
        control_gold_path=args.control_gold,
        adjudication_path=args.adjudication,
        output_path=args.output,
        report_path=args.report,
        min_items=args.min_items,
        min_controls=args.min_controls,
        min_non_controls=args.min_non_controls,
        min_kappa=args.min_kappa,
    )
    print(json.dumps({"status": report["status"], "promotion": report["promotion"], "counts": report["counts"]}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
