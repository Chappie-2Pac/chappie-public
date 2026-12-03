#!/usr/bin/env python3
"""Measure agreement between two independent Teaching-Unit reviewers.

The input files are deliberately simple JSON maps of ``unit_id`` to a review
object, for example ``{"decision": "accept", "dimensions": {...}}``.  A
packet with an ``items`` list is accepted as well.  This tool never changes a
dataset or promotes a unit: missing reviews, invalid dimensions, low sample
size, low Cohen's kappa, and unresolved disagreements keep promotion blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.llm_review_teaching_packet import ReviewDataError, _full_evidence, _load_full_records
from scripts.review_provenance import (
    validate_control_gold_metadata,
    validate_review_entries,
    validate_review_pair,
    validate_review_content,
)


REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
DEFAULT_MIN_REVIEW_ITEMS = 220
DEFAULT_MIN_REVIEW_CONTROLS = 20
DEFAULT_MIN_REVIEW_NON_CONTROLS = 200
CONTROL_GOLD_SCHEMA = "teaching-unit-control-gold-v1"
_PASS_VALUES = {"pass", "passed", "ok"}
_FAIL_VALUES = {"fail", "failed", "reject", "rejected"}
_DECISION_ALIASES = {
    "accept": "accept",
    "accepted": "accept",
    "retain": "accept",
    "reject": "reject",
    "rejected": "reject",
    "repair": "reject",
}


class DuplicateJSONKeyError(ValueError):
    """Raised when a review or packet JSON object repeats a key."""

    def __init__(self, key: object) -> None:
        self.key = str(key)
        super().__init__(f"duplicate JSON key: {self.key}")


def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJSONKeyError(key)
        result[key] = value
    return result


def _loads_review_json(raw: str) -> object:
    return json.loads(raw, object_pairs_hook=_reject_duplicate_json_keys)


def _canonical_decision(value: object) -> str | None:
    raw = str(value or "").strip().casefold()
    return _DECISION_ALIASES.get(raw)


def _canonical_dimension(value: object) -> str | None:
    raw = str(value or "").strip().casefold()
    if raw in _PASS_VALUES:
        return "pass"
    if raw in _FAIL_VALUES:
        return "fail"
    return None


def _iter_review_items(payload: object) -> Iterable[tuple[str, object]]:
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        for item in payload["items"]:
            if isinstance(item, dict):
                yield str(item.get("id") or item.get("unit_id") or ""), item
            else:
                yield "", item
        return
    if isinstance(payload, dict) and isinstance(payload.get("reviews"), dict):
        payload = payload["reviews"]
    if isinstance(payload, dict):
        for record_id, review in payload.items():
            yield str(record_id), review
        return
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                yield str(item.get("id") or item.get("unit_id") or ""), item
            else:
                yield "", item


def load_reviews(
    path: Path,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Load one reviewer map, normalized records, errors, and top-level metadata."""

    try:
        payload = _loads_review_json(path.read_text(encoding="utf-8"))
    except DuplicateJSONKeyError as exc:
        return {}, [{"kind": "duplicate_json_key", "path": str(path), "error": str(exc)}], {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {}, [{"kind": "invalid_json", "path": str(path), "error": str(exc)}], {}

    records: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    metadata = {
        key: payload.get(key)
        for key in (
            "schema",
            "reviewer",
            "packet",
            "packet_sha256",
            "records",
            "records_sha256",
            "evidence_mode",
            "reviewer_kind",
            "role",
            "rubric_version",
            "model_id",
            "prompt_version",
            "review_attestation_version",
            "review_session_id",
            "review_started_at",
            "review_attestation_sha256",
            "review_content_sha256",
        )
    } if isinstance(payload, dict) else {}
    for record_id, raw in _iter_review_items(payload):
        record_id = str(record_id).strip()
        if not record_id:
            errors.append({"kind": "missing_id"})
            continue
        if record_id in records:
            errors.append({"kind": "duplicate_id", "id": record_id})
            continue
        if not isinstance(raw, dict):
            errors.append({"kind": "review_not_object", "id": record_id})
            continue
        decision = _canonical_decision(raw.get("decision", raw.get("review_decision")))
        dimensions_raw = raw.get("dimensions", raw.get("review_dimensions"))
        dimensions = {
            name: _canonical_dimension(dimensions_raw.get(name))
            for name in REVIEW_DIMENSIONS
        } if isinstance(dimensions_raw, dict) else {name: None for name in REVIEW_DIMENSIONS}
        records[record_id] = {
            "decision": decision,
            "raw_decision": raw.get("decision", raw.get("review_decision")),
            "dimensions": dimensions,
            "notes": str(raw.get("notes") or raw.get("review_notes") or ""),
            "reviewer": raw.get("reviewer"),
            "reviewed_at": raw.get("reviewed_at"),
            "evidence_mode": raw.get("evidence_mode"),
            "evidence_truncated": raw.get("evidence_truncated"),
        }
        raw_decision = str(raw.get("decision", raw.get("review_decision")) or "").strip().casefold()
        if decision is None and raw_decision != "pending":
            errors.append({"kind": "invalid_decision", "id": record_id})
    return records, errors, metadata


def load_control_gold(
    path: Path,
    *,
    packet_sha256: str,
    records_sha256: str | None,
    expected_control_ids: set[str],
    reviewer_metadata: Iterable[dict[str, Any]] = (),
    require_human_provenance: bool = False,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], str | None]:
    """Load independently authored control labels and bind them to the gate inputs."""

    try:
        raw_bytes = path.read_bytes()
        payload = _loads_review_json(raw_bytes.decode("utf-8"))
    except DuplicateJSONKeyError as exc:
        return {}, [{"kind": "duplicate_json_key", "error": str(exc)}], None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {}, [{"kind": "invalid_control_gold", "error": str(exc)}], None
    digest = hashlib.sha256(raw_bytes).hexdigest()
    if not isinstance(payload, dict):
        return {}, [{"kind": "control_gold_not_object"}], digest
    errors: list[dict[str, Any]] = []
    if payload.get("schema") != CONTROL_GOLD_SCHEMA:
        errors.append({"kind": "invalid_control_gold_schema", "schema": payload.get("schema")})
    if payload.get("packet_sha256") != packet_sha256:
        errors.append({"kind": "control_gold_packet_hash_mismatch"})
    if records_sha256 and payload.get("records_sha256") != records_sha256:
        errors.append({"kind": "control_gold_records_hash_mismatch"})
    if require_human_provenance:
        errors.extend(
            validate_control_gold_metadata(
                payload,
                expected_packet_sha256=packet_sha256,
                expected_records_sha256=records_sha256,
                reviewer_metadata=reviewer_metadata,
                require_human=True,
            )
        )
    controls = payload.get("controls")
    if not isinstance(controls, dict):
        errors.append({"kind": "control_gold_controls_missing"})
        return {}, errors, digest
    if set(controls) != expected_control_ids:
        errors.append({
            "kind": "control_gold_ids_mismatch",
            "expected": sorted(expected_control_ids),
            "actual": sorted(str(record_id) for record_id in controls),
        })
    normalized: dict[str, dict[str, Any]] = {}
    for record_id in expected_control_ids:
        entry = controls.get(record_id)
        if not isinstance(entry, dict):
            errors.append({"kind": "control_gold_entry_incomplete", "control": record_id})
            continue
        decision = _canonical_decision(entry.get("decision"))
        dimensions_raw = entry.get("dimensions")
        dimensions = {
            name: _canonical_dimension(dimensions_raw.get(name))
            for name in REVIEW_DIMENSIONS
        } if isinstance(dimensions_raw, dict) else {name: None for name in REVIEW_DIMENSIONS}
        if decision not in {"accept", "reject"} or any(value is None for value in dimensions.values()):
            errors.append({"kind": "control_gold_entry_incomplete", "control": record_id})
            continue
        if decision == "accept" and any(value != "pass" for value in dimensions.values()):
            errors.append({"kind": "control_gold_accept_has_failure", "control": record_id})
        if decision == "reject" and not any(value == "fail" for value in dimensions.values()):
            errors.append({"kind": "control_gold_reject_has_no_failure", "control": record_id})
        normalized[record_id] = {"decision": decision, "dimensions": dimensions}
    return normalized, errors, digest


def _review_contract_errors(
    reviews: dict[str, dict[str, Any]],
    *,
    require_full_evidence: bool = False,
) -> list[dict[str, Any]]:
    """Return semantic contract errors that a loader cannot infer from labels alone."""

    errors: list[dict[str, Any]] = []
    for record_id, review in reviews.items():
        if not isinstance(review, dict):
            errors.append({"kind": "review_not_object", "id": record_id})
            continue
        decision = _canonical_decision(review.get("decision", review.get("review_decision")))
        dimensions_raw = review.get("dimensions", review.get("review_dimensions"))
        dimensions = dimensions_raw if isinstance(dimensions_raw, dict) else {}
        failed_dimensions = [
            name for name in REVIEW_DIMENSIONS
            if _canonical_dimension(dimensions.get(name)) == "fail"
        ]
        if decision == "accept":
            incomplete_dimensions = [
                name for name in REVIEW_DIMENSIONS
                if _canonical_dimension(dimensions.get(name)) is None
            ]
            if incomplete_dimensions:
                errors.append({
                    "kind": "accept_with_incomplete_dimensions",
                    "id": record_id,
                    "dimensions": incomplete_dimensions,
                })
            if failed_dimensions:
                errors.append({
                    "kind": "accept_with_failed_dimension",
                    "id": record_id,
                    "dimensions": failed_dimensions,
                })
        elif decision == "reject" and not failed_dimensions:
            errors.append({
                "kind": "reject_without_failed_dimension",
                "id": record_id,
            })
        evidence_truncated = review.get("evidence_truncated")
        if decision == "accept" and isinstance(evidence_truncated, dict) and any(
            evidence_truncated.get(name) is True for name in ("source", "unit")
        ):
            errors.append({
                "kind": "accept_with_truncated_evidence",
                "id": record_id,
            })
        if require_full_evidence and decision in {"accept", "reject"}:
            if review.get("evidence_mode") != "full_jsonl_record":
                errors.append({
                    "kind": "review_item_evidence_not_full",
                    "id": record_id,
                    "evidence_mode": review.get("evidence_mode"),
                })
            if (
                not isinstance(evidence_truncated, dict)
                or any(evidence_truncated.get(name) is True for name in ("source", "unit"))
            ):
                errors.append({
                    "kind": "review_item_evidence_truncated_or_unmarked",
                    "id": record_id,
                    "evidence_truncated": evidence_truncated,
                })
    return errors


def _cohen_kappa(left: list[str], right: list[str]) -> float | None:
    if not left or len(left) != len(right):
        return None
    total = len(left)
    observed = sum(a == b for a, b in zip(left, right, strict=True)) / total
    left_counts = Counter(left)
    right_counts = Counter(right)
    labels = set(left_counts) | set(right_counts)
    expected = sum(
        (left_counts[label] / total) * (right_counts[label] / total)
        for label in labels
    )
    if expected >= 1.0:
        # Cohen's kappa is undefined when both reviewers use one label only.
        # Do not turn prevalence-induced constant agreement into a release pass.
        return None
    return (observed - expected) / (1.0 - expected)


def evaluate(
    reviewer_a: dict[str, dict[str, Any]],
    reviewer_b: dict[str, dict[str, Any]],
    *,
    errors_a: list[dict[str, Any]] | None = None,
    errors_b: list[dict[str, Any]] | None = None,
    extra_errors: list[dict[str, Any]] | None = None,
    adjudication: dict[str, dict[str, Any]] | None = None,
    expected_ids: set[str] | None = None,
    expected_control_ids: set[str] | None = None,
    min_items: int = DEFAULT_MIN_REVIEW_ITEMS,
    min_kappa: float = 0.8,
    min_controls: int = DEFAULT_MIN_REVIEW_CONTROLS,
    min_non_controls: int | None = None,
    require_full_evidence: bool = False,
) -> dict[str, Any]:
    errors = [
        *[dict(error, reviewer="a") for error in (errors_a or [])],
        *[dict(error, reviewer="b") for error in (errors_b or [])],
        *(extra_errors or []),
        *[dict(error, reviewer="a") for error in _review_contract_errors(
            reviewer_a,
            require_full_evidence=require_full_evidence,
        )],
        *[dict(error, reviewer="b") for error in _review_contract_errors(
            reviewer_b,
            require_full_evidence=require_full_evidence,
        )],
        *[
            dict(error, reviewer="adjudication")
            for error in _review_contract_errors(
                adjudication or {},
                require_full_evidence=require_full_evidence,
            )
        ],
    ]
    ids_a = set(reviewer_a)
    ids_b = set(reviewer_b)
    common = sorted(ids_a & ids_b)
    missing_a = sorted(ids_b - ids_a)
    missing_b = sorted(ids_a - ids_b)
    expected_missing_a = sorted((expected_ids or set()) - ids_a)
    expected_missing_b = sorted((expected_ids or set()) - ids_b)
    unexpected_a = sorted(ids_a - expected_ids) if expected_ids is not None else []
    unexpected_b = sorted(ids_b - expected_ids) if expected_ids is not None else []
    comparable = [
        record_id
        for record_id in common
        if reviewer_a[record_id]["decision"] is not None
        and reviewer_b[record_id]["decision"] is not None
    ]
    decisions_a = [reviewer_a[record_id]["decision"] for record_id in comparable]
    decisions_b = [reviewer_b[record_id]["decision"] for record_id in comparable]
    decision_agreement = (
        sum(a == b for a, b in zip(decisions_a, decisions_b, strict=True)) / len(comparable)
        if comparable else None
    )
    decision_kappa = _cohen_kappa(decisions_a, decisions_b)
    disagreements = sorted(
        record_id for record_id, left, right in zip(comparable, decisions_a, decisions_b, strict=True)
        if left != right
    )

    dimension_report: dict[str, dict[str, Any]] = {}
    dimension_disagreements: dict[str, list[str]] = {}
    for dimension in REVIEW_DIMENSIONS:
        pairs = [
            record_id
            for record_id in comparable
            if reviewer_a[record_id]["dimensions"].get(dimension) is not None
            and reviewer_b[record_id]["dimensions"].get(dimension) is not None
        ]
        values_a = [reviewer_a[record_id]["dimensions"][dimension] for record_id in pairs]
        values_b = [reviewer_b[record_id]["dimensions"][dimension] for record_id in pairs]
        mismatches = [
            record_id
            for record_id, left, right in zip(pairs, values_a, values_b, strict=True)
            if left != right
        ]
        dimension_disagreements[dimension] = mismatches
        dimension_report[dimension] = {
            "comparable_items": len(pairs),
            "agreement": (
                sum(a == b for a, b in zip(values_a, values_b, strict=True)) / len(pairs)
                if pairs else None
            ),
            "cohen_kappa": _cohen_kappa(values_a, values_b),
            "disagreements": len(mismatches),
        }

    adjudication = adjudication or {}
    adjudicated_disagreements = [
        record_id
        for record_id in disagreements
        if _canonical_decision(adjudication.get(record_id, {}).get("decision")) is not None
    ]
    unresolved_disagreements = [
        record_id for record_id in disagreements if record_id not in adjudicated_disagreements
    ]
    dimension_disagreements_by_record: dict[str, list[str]] = {}
    for dimension, record_ids in dimension_disagreements.items():
        for record_id in record_ids:
            dimension_disagreements_by_record.setdefault(record_id, []).append(dimension)
    adjudicated_dimension_disagreements = [
        record_id
        for record_id, dimensions in sorted(dimension_disagreements_by_record.items())
        if isinstance(adjudication.get(record_id), dict)
        and isinstance(adjudication[record_id].get("dimensions"), dict)
        and all(
            _canonical_dimension(adjudication[record_id]["dimensions"].get(dimension)) is not None
            for dimension in dimensions
        )
    ]
    unresolved_dimension_disagreements = [
        record_id
        for record_id in sorted(dimension_disagreements_by_record)
        if record_id not in adjudicated_dimension_disagreements
    ]
    incomplete_dimensions = sorted(
        record_id
        for record_id in common
        if any(
            reviewer_a[record_id]["dimensions"].get(name) is None
            or reviewer_b[record_id]["dimensions"].get(name) is None
            for name in REVIEW_DIMENSIONS
        )
    )
    comparable_set = set(comparable)
    control_ids = expected_control_ids or set()
    control_items = len(control_ids & comparable_set)
    non_control_items = len(comparable_set - control_ids)
    if min_non_controls is not None:
        effective_min_non_controls = max(0, min_non_controls)
    elif min_items >= DEFAULT_MIN_REVIEW_ITEMS:
        # Raising the control floor must not silently reduce the required
        # number of real Teaching Units in a release-sized evaluation.
        effective_min_non_controls = DEFAULT_MIN_REVIEW_NON_CONTROLS
    else:
        # Small explicit thresholds remain useful for diagnostics and unit
        # tests; the promotion bridge applies the immutable release floor.
        effective_min_non_controls = max(0, min_items - min_controls)

    criteria = {
        "minimum_items": len(comparable) >= max(0, min_items),
        "same_item_set": not missing_a and not missing_b,
        "packet_item_set": (
            expected_ids is None
            or (ids_a == expected_ids and ids_b == expected_ids)
        ),
        "minimum_controls": (
            expected_control_ids is None
            or control_items >= max(0, min_controls)
        ),
        "minimum_non_controls": non_control_items >= effective_min_non_controls,
        "complete_dimensions": not incomplete_dimensions,
        "decision_kappa": decision_kappa is not None and decision_kappa >= min_kappa,
        "dimension_kappa": all(
            metric["cohen_kappa"] is not None and metric["cohen_kappa"] >= min_kappa
            for metric in dimension_report.values()
        ),
        "decision_disagreements_adjudicated": not unresolved_disagreements,
        "dimension_disagreements_adjudicated": not unresolved_dimension_disagreements,
        "disagreements_adjudicated": not unresolved_disagreements
        and not unresolved_dimension_disagreements,
    }
    status = "fail" if errors else ("pass" if all(criteria.values()) else "review_pending")
    return {
        "schema_version": 1,
        "status": status,
        "promotion": "eligible_for_separate_review" if status == "pass" else "blocked",
        "errors": errors[:100],
        "reviewer_counts": {"a": len(reviewer_a), "b": len(reviewer_b)},
        "missing_ids": {"from_a": missing_a[:100], "from_b": missing_b[:100]},
        "packet_ids": {
            "expected_count": len(expected_ids) if expected_ids is not None else None,
            "controls_expected": len(expected_control_ids) if expected_control_ids is not None else None,
            "missing_from_a": expected_missing_a[:100],
            "missing_from_b": expected_missing_b[:100],
            "unexpected_in_a": unexpected_a[:100],
            "unexpected_in_b": unexpected_b[:100],
        },
        "metrics": {
            "comparable_items": len(comparable),
            "control_items": control_items,
            "non_control_items": non_control_items,
            "minimum_non_controls": effective_min_non_controls,
            "decision_observed_agreement": (
                round(decision_agreement, 6) if decision_agreement is not None else None
            ),
            "decision_cohen_kappa": round(decision_kappa, 6) if decision_kappa is not None else None,
            "decision_disagreements": len(disagreements),
            "adjudicated_disagreements": len(adjudicated_disagreements),
            "unresolved_disagreements": len(unresolved_disagreements),
            "dimension_disagreements": sum(
                len(record_ids) for record_ids in dimension_disagreements.values()
            ),
            "adjudicated_dimension_disagreements": len(adjudicated_dimension_disagreements),
            "unresolved_dimension_disagreements": len(unresolved_dimension_disagreements),
            "incomplete_dimension_items": len(incomplete_dimensions),
            "dimension_agreement": dimension_report,
        },
        "criteria": criteria,
        "disagreement_ids": disagreements[:100],
        "unresolved_disagreement_ids": unresolved_disagreements[:100],
        "unresolved_dimension_disagreement_ids": unresolved_dimension_disagreements[:100],
        "dimension_disagreement_ids": {
            key: values[:100] for key, values in dimension_disagreements.items()
        },
        "interpretation": (
            "Agreement statistics describe the submitted reviewer labels; they do not prove semantic truth. "
            "A passing report is only one release-gate input and still requires source coverage, gold assertions, "
            "and an explicit human sign-off."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-a", type=Path, required=True)
    parser.add_argument("--review-b", type=Path, required=True)
    parser.add_argument("--packet", type=Path, required=True, help="The exact packet both reviewers must cover")
    parser.add_argument(
        "--records",
        type=Path,
        help=(
            "Full JSONL evidence used by both reviewers; when supplied, both review files "
            "must carry the matching records hash and full_jsonl_record evidence mode."
        ),
    )
    parser.add_argument("--adjudication", type=Path)
    parser.add_argument(
        "--control-gold",
        type=Path,
        help="Separately authored, packet-/records-bound labels for every control item",
    )
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--min-items", type=int, default=DEFAULT_MIN_REVIEW_ITEMS)
    parser.add_argument("--min-kappa", type=float, default=0.8)
    parser.add_argument("--min-controls", type=int, default=DEFAULT_MIN_REVIEW_CONTROLS)
    parser.add_argument(
        "--min-non-controls",
        type=int,
        default=None,
        help=(
            "Minimum reviewed non-control Teaching Units (default: 200 for the "
            "release-sized gate; otherwise min-items minus min-controls)"
        ),
    )
    parser.add_argument(
        "--mode",
        choices=("diagnostics", "human-gate"),
        default="diagnostics",
        help=(
            "diagnostics reports agreement without asserting human provenance; "
            "human-gate additionally requires reviewer_kind=human_independent "
            "and --records full-evidence binding"
        ),
    )
    args = parser.parse_args(argv)
    if (
        args.min_items < 0
        or args.min_controls < 0
        or (args.min_non_controls is not None and args.min_non_controls < 0)
        or not 0.0 <= args.min_kappa <= 1.0
    ):
        parser.error(
            "--min-items, --min-controls, and --min-non-controls must be non-negative; "
            "--min-kappa must be between 0 and 1"
        )
    reviews_a, errors_a, metadata_a = load_reviews(args.review_a)
    reviews_b, errors_b, metadata_b = load_reviews(args.review_b)
    adjudication: dict[str, dict[str, Any]] | None = None
    extra_errors: list[dict[str, Any]] = []
    try:
        review_a_path = args.review_a.expanduser().resolve()
        review_b_path = args.review_b.expanduser().resolve()
        if review_a_path == review_b_path:
            extra_errors.append({"kind": "same_reviewer_file", "reviewer": "metadata"})
    except OSError as exc:
        extra_errors.append({"kind": "review_path_error", "reviewer": "metadata", "error": str(exc)})

    reviewer_a = str(metadata_a.get("reviewer") or "").strip()
    reviewer_b = str(metadata_b.get("reviewer") or "").strip()
    if args.mode == "human-gate" and not args.records:
        extra_errors.append({
            "kind": "full_records_file_required",
            "reviewer": "metadata",
            "message": "human-gate requires --records so the complete evidence is hash-bound",
        })
    if args.mode == "human-gate" and not args.control_gold:
        extra_errors.append({
            "kind": "control_gold_required",
            "reviewer": "control_gold",
            "message": "human-gate requires separately authored control labels",
        })
    if not reviewer_a:
        extra_errors.append({"kind": "missing_reviewer_identity", "reviewer": "a"})
    if not reviewer_b:
        extra_errors.append({"kind": "missing_reviewer_identity", "reviewer": "b"})
    if reviewer_a and reviewer_b and reviewer_a == reviewer_b:
        extra_errors.append({"kind": "reviewer_identity_not_independent", "reviewer": reviewer_a})
    if args.mode == "human-gate":
        extra_errors.extend(
            validate_review_pair(
                metadata_a,
                metadata_b,
                packet_sha256=None,
                require_human=True,
            )
        )
        extra_errors.extend(
            validate_review_entries(reviews_a, reviewer=reviewer_a, label="a")
        )
        extra_errors.extend(
            validate_review_entries(reviews_b, reviewer=reviewer_b, label="b")
        )
        extra_errors.extend(validate_review_content(metadata_a, reviews_a, label="a"))
        extra_errors.extend(validate_review_content(metadata_b, reviews_b, label="b"))

    records_sha256 = ""
    if args.records:
        try:
            records_sha256 = hashlib.sha256(args.records.read_bytes()).hexdigest()
        except OSError as exc:
            extra_errors.append({"kind": "records_read_error", "reviewer": "records", "error": str(exc)})
    metadata_records = {
        label: str(metadata.get("records_sha256") or "").strip()
        for label, metadata in (("a", metadata_a), ("b", metadata_b))
    }
    if metadata_records["a"] or metadata_records["b"]:
        if not metadata_records["a"] or not metadata_records["b"]:
            extra_errors.append({
                "kind": "review_evidence_mismatch",
                "reviewer": "metadata",
                "records_sha256": metadata_records,
            })
        elif metadata_records["a"] != metadata_records["b"]:
            extra_errors.append({
                "kind": "records_hash_mismatch_between_reviewers",
                "reviewer": "metadata",
                "records_sha256": metadata_records,
            })
        if metadata_a.get("evidence_mode") != metadata_b.get("evidence_mode"):
            extra_errors.append({
                "kind": "review_evidence_mode_mismatch",
                "reviewer": "metadata",
                "evidence_mode": {
                    "a": metadata_a.get("evidence_mode"),
                    "b": metadata_b.get("evidence_mode"),
                },
            })
    if args.records:
        for label, metadata in (("a", metadata_a), ("b", metadata_b)):
            if metadata.get("evidence_mode") != "full_jsonl_record":
                extra_errors.append({
                    "kind": "review_evidence_not_full",
                    "reviewer": label,
                    "evidence_mode": metadata.get("evidence_mode"),
                })
            if not records_sha256 or metadata.get("records_sha256") != records_sha256:
                extra_errors.append({
                    "kind": "records_hash_mismatch",
                    "reviewer": label,
                    "expected": records_sha256 or None,
                    "actual": metadata.get("records_sha256"),
                })

    packet_sha256 = ""
    packet_payload: object | None = None
    try:
        packet_bytes = args.packet.read_bytes()
        packet_sha256 = hashlib.sha256(packet_bytes).hexdigest()
        try:
            packet_payload = _loads_review_json(packet_bytes.decode("utf-8"))
        except DuplicateJSONKeyError as exc:
            extra_errors.append({"kind": "duplicate_json_key", "reviewer": "packet", "error": str(exc)})
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            extra_errors.append({"kind": "invalid_packet_json", "reviewer": "packet", "error": str(exc)})
    except OSError as exc:
        extra_errors.append({"kind": "packet_read_error", "reviewer": "packet", "error": str(exc)})

    for label, metadata in (("a", metadata_a), ("b", metadata_b)):
        if metadata.get("schema") != "teaching-unit-review-v1":
            extra_errors.append({"kind": "invalid_reviewer_schema", "reviewer": label})
        if not metadata.get("packet_sha256"):
            extra_errors.append({"kind": "missing_packet_hash", "reviewer": label})
        elif packet_sha256 and metadata.get("packet_sha256") != packet_sha256:
            extra_errors.append({"kind": "packet_hash_mismatch", "reviewer": label})
        if args.mode == "human-gate" and metadata.get("reviewer_kind") != "human_independent":
            extra_errors.append({
                "kind": "reviewer_not_human_independent",
                "reviewer": label,
                "reviewer_kind": metadata.get("reviewer_kind"),
            })

    if args.adjudication:
        adjudication, adjudication_errors, adjudication_metadata = load_reviews(args.adjudication)
        extra_errors.extend(dict(error, reviewer="adjudication") for error in adjudication_errors)
        if adjudication_metadata.get("schema") != "teaching-unit-review-v1":
            extra_errors.append({"kind": "invalid_reviewer_schema", "reviewer": "adjudication"})
        adjudicator = str(adjudication_metadata.get("reviewer") or "").strip()
        if not adjudicator:
            extra_errors.append({"kind": "missing_reviewer_identity", "reviewer": "adjudication"})
        elif adjudicator in {reviewer_a, reviewer_b}:
            extra_errors.append({"kind": "adjudicator_not_independent", "reviewer": adjudicator})
        if not adjudication_metadata.get("packet_sha256"):
            extra_errors.append({"kind": "missing_packet_hash", "reviewer": "adjudication"})
        elif packet_sha256 and adjudication_metadata.get("packet_sha256") != packet_sha256:
            extra_errors.append({"kind": "packet_hash_mismatch", "reviewer": "adjudication"})
        if args.mode == "human-gate" and adjudication_metadata.get("reviewer_kind") != "human_independent":
            extra_errors.append({
                "kind": "reviewer_not_human_independent",
                "reviewer": "adjudication",
                "reviewer_kind": adjudication_metadata.get("reviewer_kind"),
            })
        if args.records:
            if adjudication_metadata.get("evidence_mode") != "full_jsonl_record":
                extra_errors.append({
                    "kind": "review_evidence_not_full",
                    "reviewer": "adjudication",
                    "evidence_mode": adjudication_metadata.get("evidence_mode"),
                })
            if not records_sha256 or adjudication_metadata.get("records_sha256") != records_sha256:
                extra_errors.append({
                    "kind": "records_hash_mismatch",
                    "reviewer": "adjudication",
                    "expected": records_sha256 or None,
                    "actual": adjudication_metadata.get("records_sha256"),
                })
        if args.mode == "human-gate":
            adjudicator = str(adjudication_metadata.get("reviewer") or "").strip()
            extra_errors.extend(
                validate_review_session(
                    adjudication_metadata,
                    label="adjudication",
                    expected_packet_sha256=packet_sha256 or None,
                    require_human=True,
                )
            )
            extra_errors.extend(
                validate_review_entries(
                    adjudication or {},
                    reviewer=adjudicator,
                    label="adjudication",
                )
            )
            extra_errors.extend(
                validate_review_content(
                    adjudication_metadata,
                    adjudication or {},
                    label="adjudication",
                )
            )
            extra_errors.extend(
                validate_review_pair(
                    metadata_a,
                    adjudication_metadata,
                    packet_sha256=packet_sha256 or None,
                    require_human=True,
                )
            )
            extra_errors.extend(
                validate_review_pair(
                    metadata_b,
                    adjudication_metadata,
                    packet_sha256=packet_sha256 or None,
                    require_human=True,
                )
            )
    expected_ids: set[str] | None = None
    expected_control_ids: set[str] | None = None
    if packet_payload is None:
        if packet_sha256:
            extra_errors.append({
                "kind": "invalid_packet",
                "reviewer": "packet",
                "error": "packet bytes could not be decoded",
            })
    else:
        try:
            if not isinstance(packet_payload, dict) or packet_payload.get("schema") != "teaching-unit-review-v1":
                raise ValueError("packet has unsupported or missing schema")
            packet_items = packet_payload.get("items") if isinstance(packet_payload, dict) else None
            if not isinstance(packet_items, list):
                raise ValueError("packet must contain an items list")
            if any(not isinstance(item, dict) for item in packet_items):
                raise ValueError("packet contains a non-object item")
            packet_ids = [str(item.get("id") or item.get("unit_id") or "").strip() for item in packet_items]
            if any(not record_id for record_id in packet_ids) or len(set(packet_ids)) != len(packet_ids):
                raise ValueError("packet contains missing or duplicate ids")
            expected_ids = set(packet_ids)
            expected_control_ids = {
                str(item.get("id") or item.get("unit_id") or "").strip()
                for item in packet_items
                if isinstance(item, dict) and item.get("control") is True
            }
            if args.records:
                packet_input_sha256 = str(packet_payload.get("input_sha256") or "").strip()
                if not packet_input_sha256:
                    extra_errors.append({
                        "kind": "packet_missing_input_sha256",
                        "reviewer": "packet",
                    })
                elif not records_sha256 or packet_input_sha256 != records_sha256:
                    extra_errors.append({
                        "kind": "records_packet_hash_mismatch",
                        "reviewer": "packet",
                        "expected": packet_input_sha256,
                        "actual": records_sha256 or None,
                    })
                try:
                    full_records, full_records_hash = _load_full_records(
                        args.records,
                        expected_ids,
                    )
                    missing_records = sorted(expected_ids - set(full_records))
                    if missing_records:
                        extra_errors.append({
                            "kind": "full_records_missing_ids",
                            "reviewer": "records",
                            "ids": missing_records[:100],
                        })
                    if records_sha256 and full_records_hash != records_sha256:
                        extra_errors.append({
                            "kind": "records_hash_mismatch_during_load",
                            "reviewer": "records",
                        })
                    for item in packet_items:
                        record_id = str(item.get("id") or item.get("unit_id") or "").strip()
                        record = full_records.get(record_id)
                        if record is None:
                            continue
                        try:
                            _full_evidence(item, record)
                        except ReviewDataError as exc:
                            extra_errors.append({
                                "kind": "full_record_evidence_error",
                                "reviewer": "records",
                                "id": record_id,
                                "error": str(exc),
                            })
                except (OSError, ReviewDataError) as exc:
                    extra_errors.append({
                        "kind": "full_records_error",
                        "reviewer": "records",
                        "error": str(exc),
                    })
        except (AttributeError, TypeError, ValueError) as exc:
            extra_errors.append({"kind": "invalid_packet", "reviewer": "packet", "error": str(exc)})
    control_gold_labels: dict[str, dict[str, Any]] = {}
    control_gold_sha256: str | None = None
    if args.control_gold:
        if expected_control_ids is None or not packet_sha256:
            extra_errors.append({
                "kind": "control_gold_unbound",
                "reviewer": "control_gold",
                "message": "control gold requires a valid packet with control IDs",
            })
        else:
            control_gold_labels, control_gold_errors, control_gold_sha256 = load_control_gold(
                args.control_gold,
                packet_sha256=packet_sha256,
                records_sha256=records_sha256 or None,
                expected_control_ids=expected_control_ids,
                reviewer_metadata=(metadata_a, metadata_b, adjudication_metadata)
                if args.adjudication
                else (metadata_a, metadata_b),
                require_human_provenance=args.mode == "human-gate",
            )
            extra_errors.extend(dict(error, reviewer="control_gold") for error in control_gold_errors)
            if not control_gold_errors:
                for label, reviews in (("a", reviews_a), ("b", reviews_b)):
                    for record_id, expected in control_gold_labels.items():
                        actual = reviews.get(record_id)
                        if not actual or (
                            actual.get("decision") != expected["decision"]
                            or actual.get("dimensions") != expected["dimensions"]
                        ):
                            extra_errors.append({
                                "kind": "control_label_mismatch",
                                "reviewer": label,
                                "control": record_id,
                            })
    report = evaluate(
        reviews_a,
        reviews_b,
        errors_a=errors_a,
        errors_b=errors_b,
        extra_errors=extra_errors,
        adjudication=adjudication,
        expected_ids=expected_ids,
        expected_control_ids=expected_control_ids,
        min_items=args.min_items,
        min_kappa=args.min_kappa,
        min_controls=args.min_controls,
        min_non_controls=args.min_non_controls,
        require_full_evidence=bool(args.records),
    )
    report["packet_sha256"] = packet_sha256 or None
    report["control_gold_sha256"] = control_gold_sha256
    report["reviewer_metadata"] = {
        "a": {
            "reviewer": reviewer_a or None,
            "schema": metadata_a.get("schema"),
            "packet_sha256": metadata_a.get("packet_sha256"),
            "records_sha256": metadata_a.get("records_sha256"),
            "evidence_mode": metadata_a.get("evidence_mode"),
            "reviewer_kind": metadata_a.get("reviewer_kind"),
            "role": metadata_a.get("role"),
            "rubric_version": metadata_a.get("rubric_version"),
            "model_id": metadata_a.get("model_id"),
            "prompt_version": metadata_a.get("prompt_version"),
            "review_attestation_version": metadata_a.get("review_attestation_version"),
            "review_session_id": metadata_a.get("review_session_id"),
            "review_started_at": metadata_a.get("review_started_at"),
            "review_attestation_sha256": metadata_a.get("review_attestation_sha256"),
            "review_content_sha256": metadata_a.get("review_content_sha256"),
        },
        "b": {
            "reviewer": reviewer_b or None,
            "schema": metadata_b.get("schema"),
            "packet_sha256": metadata_b.get("packet_sha256"),
            "records_sha256": metadata_b.get("records_sha256"),
            "evidence_mode": metadata_b.get("evidence_mode"),
            "reviewer_kind": metadata_b.get("reviewer_kind"),
            "role": metadata_b.get("role"),
            "rubric_version": metadata_b.get("rubric_version"),
            "model_id": metadata_b.get("model_id"),
            "prompt_version": metadata_b.get("prompt_version"),
            "review_attestation_version": metadata_b.get("review_attestation_version"),
            "review_session_id": metadata_b.get("review_session_id"),
            "review_started_at": metadata_b.get("review_started_at"),
            "review_attestation_sha256": metadata_b.get("review_attestation_sha256"),
            "review_content_sha256": metadata_b.get("review_content_sha256"),
        },
    }
    if args.adjudication:
        report["reviewer_metadata"]["adjudication"] = {
            "reviewer": str(adjudication_metadata.get("reviewer") or "").strip() or None,
            "schema": adjudication_metadata.get("schema"),
            "packet_sha256": adjudication_metadata.get("packet_sha256"),
            "records_sha256": adjudication_metadata.get("records_sha256"),
            "evidence_mode": adjudication_metadata.get("evidence_mode"),
            "reviewer_kind": adjudication_metadata.get("reviewer_kind"),
            "role": adjudication_metadata.get("role"),
            "rubric_version": adjudication_metadata.get("rubric_version"),
            "model_id": adjudication_metadata.get("model_id"),
            "prompt_version": adjudication_metadata.get("prompt_version"),
            "review_attestation_version": adjudication_metadata.get("review_attestation_version"),
            "review_session_id": adjudication_metadata.get("review_session_id"),
            "review_started_at": adjudication_metadata.get("review_started_at"),
            "review_attestation_sha256": adjudication_metadata.get("review_attestation_sha256"),
            "review_content_sha256": adjudication_metadata.get("review_content_sha256"),
        }
    reviewer_kinds = {
        label: metadata.get("reviewer_kind")
        for label, metadata in (("a", metadata_a), ("b", metadata_b))
    }
    if args.adjudication:
        reviewer_kinds["adjudication"] = adjudication_metadata.get("reviewer_kind")
    report["human_gate"] = (
        "pass"
        if args.mode == "human-gate"
        and args.records
        and control_gold_sha256
        and report["status"] == "pass"
        and all(kind == "human_independent" for kind in reviewer_kinds.values())
        else "blocked"
    )
    report["review_mode"] = args.mode
    if report["human_gate"] != "pass":
        report["promotion"] = "blocked"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "metrics": report["metrics"]}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
