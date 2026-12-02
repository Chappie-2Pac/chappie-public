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
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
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


def load_reviews(path: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Load one reviewer map and return normalized records plus structural errors."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, [{"kind": "invalid_json", "path": str(path), "error": str(exc)}]

    records: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    for record_id, raw in _iter_review_items(payload):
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
        dimensions_raw = raw.get("dimensions")
        dimensions = {
            name: _canonical_dimension(dimensions_raw.get(name))
            for name in REVIEW_DIMENSIONS
        } if isinstance(dimensions_raw, dict) else {name: None for name in REVIEW_DIMENSIONS}
        records[record_id] = {
            "decision": decision,
            "raw_decision": raw.get("decision", raw.get("review_decision")),
            "dimensions": dimensions,
            "notes": str(raw.get("notes") or raw.get("review_notes") or ""),
        }
        if decision is None:
            errors.append({"kind": "invalid_decision", "id": record_id})
    return records, errors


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
        return 1.0 if observed >= 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


def evaluate(
    reviewer_a: dict[str, dict[str, Any]],
    reviewer_b: dict[str, dict[str, Any]],
    *,
    errors_a: list[dict[str, Any]] | None = None,
    errors_b: list[dict[str, Any]] | None = None,
    extra_errors: list[dict[str, Any]] | None = None,
    adjudication: dict[str, dict[str, Any]] | None = None,
    min_items: int = 200,
    min_kappa: float = 0.8,
) -> dict[str, Any]:
    errors = [
        *[dict(error, reviewer="a") for error in (errors_a or [])],
        *[dict(error, reviewer="b") for error in (errors_b or [])],
        *(extra_errors or []),
    ]
    ids_a = set(reviewer_a)
    ids_b = set(reviewer_b)
    common = sorted(ids_a & ids_b)
    missing_a = sorted(ids_b - ids_a)
    missing_b = sorted(ids_a - ids_b)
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
    incomplete_dimensions = sorted(
        record_id
        for record_id in common
        if any(
            reviewer_a[record_id]["dimensions"].get(name) is None
            or reviewer_b[record_id]["dimensions"].get(name) is None
            for name in REVIEW_DIMENSIONS
        )
    )

    criteria = {
        "minimum_items": len(comparable) >= max(0, min_items),
        "same_item_set": not missing_a and not missing_b,
        "complete_dimensions": not incomplete_dimensions,
        "decision_kappa": decision_kappa is not None and decision_kappa >= min_kappa,
        "dimension_kappa": all(
            metric["cohen_kappa"] is not None and metric["cohen_kappa"] >= min_kappa
            for metric in dimension_report.values()
        ),
        "disagreements_adjudicated": not unresolved_disagreements,
    }
    status = "fail" if errors else ("pass" if all(criteria.values()) else "review_pending")
    return {
        "schema_version": 1,
        "status": status,
        "promotion": "eligible_for_separate_review" if status == "pass" else "blocked",
        "errors": errors[:100],
        "reviewer_counts": {"a": len(reviewer_a), "b": len(reviewer_b)},
        "missing_ids": {"from_a": missing_a[:100], "from_b": missing_b[:100]},
        "metrics": {
            "comparable_items": len(comparable),
            "decision_observed_agreement": (
                round(decision_agreement, 6) if decision_agreement is not None else None
            ),
            "decision_cohen_kappa": round(decision_kappa, 6) if decision_kappa is not None else None,
            "decision_disagreements": len(disagreements),
            "adjudicated_disagreements": len(adjudicated_disagreements),
            "unresolved_disagreements": len(unresolved_disagreements),
            "incomplete_dimension_items": len(incomplete_dimensions),
            "dimension_agreement": dimension_report,
        },
        "criteria": criteria,
        "disagreement_ids": disagreements[:100],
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
    parser.add_argument("--adjudication", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--min-items", type=int, default=200)
    parser.add_argument("--min-kappa", type=float, default=0.8)
    args = parser.parse_args(argv)
    if args.min_items < 0 or not 0.0 <= args.min_kappa <= 1.0:
        parser.error("--min-items must be non-negative and --min-kappa must be between 0 and 1")
    reviews_a, errors_a = load_reviews(args.review_a)
    reviews_b, errors_b = load_reviews(args.review_b)
    adjudication: dict[str, dict[str, Any]] | None = None
    extra_errors: list[dict[str, Any]] = []
    if args.adjudication:
        adjudication, adjudication_errors = load_reviews(args.adjudication)
        extra_errors.extend(dict(error, reviewer="adjudication") for error in adjudication_errors)
    report = evaluate(
        reviews_a,
        reviews_b,
        errors_a=errors_a,
        errors_b=errors_b,
        extra_errors=extra_errors,
        adjudication=adjudication,
        min_items=args.min_items,
        min_kappa=args.min_kappa,
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "metrics": report["metrics"]}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
