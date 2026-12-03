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
from pathlib import Path
from typing import Any

SCHEMA = "teaching-unit-review-handoff-v1"
PACKET_SCHEMA = "teaching-unit-review-v1"
PREFLIGHT_SCHEMA = "teaching-unit-review-preflight-v1"
MIN_ITEMS = 220
MIN_NON_CONTROLS = 200
MIN_CONTROLS = 20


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
    return json.loads(path.read_text(encoding="utf-8"))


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
    try:
        manifest = _load(path)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "schema": "teaching-unit-review-handoff-validation-v1",
            "input": str(path),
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

    agreement_path = _resolve(
        review_outputs.get("agreement", {}).get("path") if isinstance(review_outputs.get("agreement"), dict) else None,
        base,
    )
    human_gate = "blocked"
    if all(review_presence[label] == "present" for label in ("reviewer_a", "reviewer_b", "agreement")) and agreement_path:
        try:
            agreement = _load(agreement_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"kind": "invalid_agreement", "error": str(exc)})
        else:
            if isinstance(agreement, dict) and agreement.get("human_gate") == "pass" and agreement.get("status") == "pass":
                human_gate = "pass"
            else:
                errors.append({"kind": "agreement_does_not_pass_human_gate"})

    report = {
        "schema": "teaching-unit-review-handoff-validation-v1",
        "input": str(path),
        "status": "ok" if not errors else "invalid",
        "human_gate": human_gate,
        "promotion": "blocked",
        "artifact_hashes": {
            "packet": packet_hash,
            "records": records_hash,
            "preflight": preflight_hash,
            "validation": validation_hash,
        },
        "review_outputs": review_presence,
        "pending": sorted(set(pending)),
        "errors": errors[:100],
        "reports_loaded": sorted(loaded_reports),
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
