#!/usr/bin/env python3
"""Build a hash-bound handoff manifest for the Teaching-Unit release gate.

The manifest joins the exact packet, full JSONL evidence, deterministic
preflight, structural validation, and the expected independent review outputs.
It is a handoff artifact, not a review decision: absent reviewer files remain
pending and the generated manifest always keeps promotion blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
SCHEMA = "teaching-unit-review-handoff-v1"
PACKET_SCHEMA = "teaching-unit-review-v1"
PREFLIGHT_SCHEMA = "teaching-unit-review-preflight-v1"
MIN_ITEMS = 220
MIN_NON_CONTROLS = 200
MIN_CONTROLS = 20
MIN_KAPPA = 0.8
SOURCE_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def resolve_source_commit(value: str | None = None) -> str:
    """Resolve the code revision that produced the handoff artifacts."""

    requested = str(value or "HEAD").strip()
    if SOURCE_COMMIT_RE.fullmatch(requested.casefold()):
        return requested.casefold()
    try:
        resolved = subprocess.run(
            ["git", "rev-parse", f"{requested}^{{commit}}"],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ).stdout.strip().casefold()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"could not resolve source commit {requested!r}") from exc
    if not SOURCE_COMMIT_RE.fullmatch(resolved):
        raise ValueError(f"resolved source commit is invalid: {resolved!r}")
    return resolved


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def _record_id(item: dict[str, Any]) -> str:
    return str(item.get("id") or item.get("unit_id") or "").strip()


def _read_record_ids(path: Path) -> tuple[int, set[str]]:
    ids: set[str] = set()
    count = 0
    with path.open(encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
            if not isinstance(item, dict):
                raise ValueError(f"record at {path}:{line_number} is not an object")
            record_id = _record_id(item)
            if not record_id:
                raise ValueError(f"record at {path}:{line_number} has no id")
            if record_id in ids:
                raise ValueError(f"duplicate record id in {path}: {record_id}")
            ids.add(record_id)
            count += 1
    return count, ids


def _read_record_provenance(path: Path) -> tuple[int, set[str], dict[str, dict[str, Any]]]:
    """Read records once and retain the source binding for packet IDs."""

    ids: set[str] = set()
    records: dict[str, dict[str, Any]] = {}
    count = 0
    with path.open(encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
            if not isinstance(item, dict):
                raise ValueError(f"record at {path}:{line_number} is not an object")
            record_id = _record_id(item)
            if not record_id:
                raise ValueError(f"record at {path}:{line_number} has no id")
            if record_id in ids:
                raise ValueError(f"duplicate record id in {path}: {record_id}")
            ids.add(record_id)
            records[record_id] = item
            count += 1
    return count, ids, records


def _source_inventory(
    records: dict[str, dict[str, Any]],
    packet_ids: set[str],
    *,
    source_root: Path,
) -> tuple[str, list[dict[str, str]], list[str]]:
    """Bind every reviewed record to an existing source file under one root."""

    root = source_root.expanduser().resolve()
    if not root.is_dir():
        return "", [], [f"source root is not a directory: {root}"]
    entries: list[dict[str, str]] = []
    errors: list[str] = []
    for record_id in sorted(packet_ids):
        record = records.get(record_id)
        if record is None:
            errors.append(f"missing record for source binding: {record_id}")
            continue
        raw_path = str(record.get("source_path") or "").strip()
        raw_hash = str(record.get("source_sha256") or "").strip().casefold()
        if not raw_path:
            errors.append(f"record has no source_path: {record_id}")
            continue
        candidate = Path(raw_path).expanduser()
        resolved = (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
        try:
            relative = resolved.relative_to(root)
        except ValueError:
            errors.append(f"source path escapes source root: {record_id}")
            continue
        if not resolved.is_file():
            errors.append(f"source file is missing: {record_id}: {resolved}")
            continue
        actual_hash = hashlib.sha256(resolved.read_bytes()).hexdigest()
        if raw_hash != actual_hash:
            errors.append(f"source hash mismatch: {record_id}")
            continue
        entries.append({
            "unit_id": record_id,
            "relative_path": relative.as_posix(),
            "sha256": actual_hash,
        })
    canonical = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), entries, errors


def _output_descriptor(
    path: Path,
    *,
    required: bool,
    status: str,
    role: str,
) -> dict[str, Any]:
    descriptor: dict[str, Any] = {
        "path": str(path),
        "required": required,
        "status": status,
        "role": role,
    }
    if path.is_file():
        descriptor["sha256"] = sha256_file(path)
        descriptor["status"] = "present"
    return descriptor


def build_manifest(
    *,
    packet_path: Path,
    records_path: Path,
    preflight_path: Path,
    validation_path: Path,
    output_path: Path,
    review_a: Path,
    review_b: Path,
    adjudication: Path,
    agreement: Path,
    control_gold: Path,
    source_root: Path | None = None,
    artifact_run_id: str = "",
    source_report: Path | None = None,
    source_commit: str | None = None,
) -> dict[str, Any]:
    provenance_explicit = source_root is not None and bool(str(artifact_run_id or "").strip())
    source_root = source_root or packet_path.parent
    artifact_run_id = str(artifact_run_id or "unattributed-manifest").strip()
    output_resolved = output_path.expanduser().resolve()
    input_paths = (
        packet_path,
        records_path,
        preflight_path,
        validation_path,
        review_a,
        review_b,
        adjudication,
        agreement,
        control_gold,
    )
    collisions = [
        str(candidate)
        for candidate in input_paths
        if output_resolved == candidate.expanduser().resolve()
    ]
    if collisions:
        raise ValueError(
            "handoff output must not overwrite an input artifact: "
            + ", ".join(collisions)
        )
    packet = load_json(packet_path)
    preflight = load_json(preflight_path)
    validation = load_json(validation_path)
    resolved_source_commit = resolve_source_commit(source_commit)
    errors: list[str] = []

    packet_sha256 = sha256_file(packet_path)
    records_sha256 = sha256_file(records_path)
    items = packet.get("items")
    if packet.get("schema") != PACKET_SCHEMA:
        errors.append(f"packet schema must be {PACKET_SCHEMA}")
    if not isinstance(items, list):
        errors.append("packet items must be a list")
        items = []
    packet_ids: set[str] = set()
    duplicate_ids: list[str] = []
    controls = 0
    pending = 0
    for item in items:
        if not isinstance(item, dict):
            errors.append("packet contains a non-object item")
            continue
        record_id = _record_id(item)
        if not record_id:
            errors.append("packet contains an item without an id")
        elif record_id in packet_ids:
            duplicate_ids.append(record_id)
        packet_ids.add(record_id)
        controls += int(item.get("control") is True)
        pending += int(item.get("review_decision") == "pending")
    if duplicate_ids:
        errors.append(f"packet contains duplicate ids: {duplicate_ids[:5]}")

    record_count, record_ids, records = _read_record_provenance(records_path)
    missing_records = sorted(packet_ids - record_ids)
    if missing_records:
        errors.append(f"full records missing packet ids: {missing_records[:5]}")
    packet_input_sha256 = str(packet.get("input_sha256") or "").strip()
    if packet_input_sha256 != records_sha256:
        errors.append("packet input_sha256 does not match the full records file")
    if len(items) != MIN_ITEMS:
        errors.append(f"packet must contain {MIN_ITEMS} items, got {len(items)}")
    non_controls = len(items) - controls
    if non_controls < MIN_NON_CONTROLS:
        errors.append(f"packet must contain at least {MIN_NON_CONTROLS} non-controls, got {non_controls}")
    if controls < MIN_CONTROLS:
        errors.append(f"packet must contain at least {MIN_CONTROLS} controls, got {controls}")

    source_inventory_sha256, source_inventory, source_inventory_errors = _source_inventory(
        records,
        packet_ids,
        source_root=source_root,
    )
    errors.extend(source_inventory_errors)
    source_report_descriptor: dict[str, Any] | None = None
    if source_report is not None:
        if not source_report.is_file():
            errors.append(f"source report is missing: {source_report}")
        else:
            try:
                source_report_payload = load_json(source_report)
                if source_report_payload.get("schema") != "teaching-source-report-v1":
                    errors.append("source report has an unsupported schema")
                if source_report_payload.get("records_sha256") != records_sha256:
                    errors.append(
                        "source report records_sha256 does not match the full records file"
                    )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"source report is invalid: {exc}")
            if source_report.is_file():
                source_report_descriptor = {
                    "path": str(source_report),
                    "sha256": sha256_file(source_report),
                    "schema": "teaching-source-report-v1",
                    "records_sha256": records_sha256,
                }

    if preflight.get("schema") != PREFLIGHT_SCHEMA:
        errors.append(f"preflight schema must be {PREFLIGHT_SCHEMA}")
    if preflight.get("packet_sha256") != packet_sha256:
        errors.append("preflight packet hash does not match the packet")
    if preflight.get("records_sha256") != records_sha256:
        errors.append("preflight records hash does not match the full records")
    if preflight.get("status") != "ok":
        errors.append("preflight status is not ok")
    if preflight.get("promotion") != "blocked":
        errors.append("preflight must remain promotion blocked")

    validation_counts = validation.get("counts")
    if not isinstance(validation_counts, dict):
        errors.append("validation counts are missing")
        validation_counts = {}
    if validation.get("status") != "ok":
        errors.append("packet validation status is not ok")
    if validation.get("promotion") != "blocked":
        errors.append("packet validation must remain promotion blocked")
    if validation_counts.get("items") != len(items):
        errors.append("packet validation item count does not match the packet")
    if validation_counts.get("decision_pending") != pending:
        errors.append("packet validation pending count does not match the packet")

    manifest: dict[str, Any] = {
        "schema": SCHEMA,
        "source_commit": resolved_source_commit,
        "status": "human_reviews_pending",
        "promotion": "blocked",
        "packet": {
            "path": str(packet_path),
            "sha256": packet_sha256,
            "schema": packet.get("schema"),
            "items": len(items),
            "real_non_control_units": non_controls,
            "controls": controls,
            "pending": pending,
        },
        "records": {
            "path": str(records_path),
            "sha256": records_sha256,
            "records": record_count,
            "packet_input_sha256": packet_input_sha256,
        },
        "preflight": {
            "path": str(preflight_path),
            "sha256": sha256_file(preflight_path),
            "schema": preflight.get("schema"),
            "status": preflight.get("status"),
            "promotion": preflight.get("promotion"),
            "counts": preflight.get("counts", {}),
        },
        "validation": {
            "path": str(validation_path),
            "sha256": sha256_file(validation_path),
            "status": validation.get("status"),
            "promotion": validation.get("promotion"),
            "counts": validation_counts,
        },
        "provenance": {
            "mode": "explicit" if provenance_explicit else "inferred",
            "artifact_run_id": artifact_run_id,
            "source_root": str(source_root.expanduser().resolve()),
            "source_inventory_sha256": source_inventory_sha256,
            "source_inventory_records": len(source_inventory),
            "source_report": source_report_descriptor,
        },
        "rubric": {
            "schema": "teaching-unit-review-v1",
            "version": "teaching-unit-rubric-v1",
            "dimensions": list(REVIEW_DIMENSIONS),
            "decision_values": ["accept", "reject"],
        },
        "review_outputs": {
            "reviewer_a": _output_descriptor(
                review_a, required=True, status="pending", role="review"
            ),
            "reviewer_b": _output_descriptor(
                review_b, required=True, status="pending", role="review"
            ),
            "adjudication": _output_descriptor(
                adjudication,
                required=False,
                status="pending_if_disagreement",
                role="adjudicator",
            ),
            "agreement": _output_descriptor(
                agreement, required=True, status="pending", role="agreement_evaluation"
            ),
            "control_gold": _output_descriptor(
                control_gold, required=True, status="pending", role="control_gold"
            ),
        },
        "gate": {
            "minimum_items": MIN_ITEMS,
            "minimum_non_controls": MIN_NON_CONTROLS,
            "minimum_controls": MIN_CONTROLS,
            "minimum_cohen_kappa": MIN_KAPPA,
            "human_gate": "blocked",
            "reason": (
                "Two independent human reviews, separately authored control gold, "
                "and any required tiebreaker are pending."
            ),
        },
        "commands": {
            "review_a": (
                "python3 scripts/review_teaching_packet.py "
                f"--input {packet_path} --records {records_path} "
                f"--output {review_a} --reviewer reviewer-a "
                "--attestation \"$CHAPPIE_REVIEW_ATTESTATION_A\""
            ),
            "review_b": (
                "python3 scripts/review_teaching_packet.py "
                f"--input {packet_path} --records {records_path} "
                f"--output {review_b} --reviewer reviewer-b "
                "--attestation \"$CHAPPIE_REVIEW_ATTESTATION_B\""
            ),
            "agreement": (
                "python3 scripts/evaluate_review_agreement.py "
                f"--packet {packet_path} --records {records_path} "
                f"--review-a {review_a} --review-b {review_b} "
                f"--control-gold {control_gold} "
                f"--report {agreement} --mode human-gate"
            ),
            "control_gold": (
                "Create a separately authored control-gold file bound to this "
                f"packet ({packet_path}) and full records ({records_path}) "
                f"at {control_gold}; do not derive labels from automated quality flags."
            ),
            "provenance": (
                "This handoff is bound to artifact run "
                f"{artifact_run_id!r}, source root {source_root}, and the exact "
                f"source inventory digest {source_inventory_sha256}."
            ),
        },
        "interpretation": (
            "This manifest binds deterministic evidence and identifies the "
            "review outputs required for the release gate. It never supplies "
            "human decisions; missing reviews keep promotion blocked."
        ),
    }
    if errors:
        manifest["status"] = "invalid_handoff"
        manifest["errors"] = errors
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--review-a", type=Path, required=True)
    parser.add_argument("--review-b", type=Path, required=True)
    parser.add_argument("--adjudication", type=Path, required=True)
    parser.add_argument("--agreement", type=Path, required=True)
    parser.add_argument("--control-gold", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--artifact-run-id", required=True)
    parser.add_argument("--source-report", type=Path)
    parser.add_argument(
        "--source-commit",
        default="HEAD",
        help="Git commit that produced the reviewed artifacts (default: HEAD)",
    )
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(
            packet_path=args.packet,
            records_path=args.records,
            preflight_path=args.preflight,
            validation_path=args.validation,
            output_path=args.output,
            review_a=args.review_a,
            review_b=args.review_b,
            adjudication=args.adjudication,
            agreement=args.agreement,
            control_gold=args.control_gold,
            source_root=args.source_root,
            artifact_run_id=args.artifact_run_id,
            source_report=args.source_report,
            source_commit=args.source_commit,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "status": manifest["status"],
                "promotion": manifest["promotion"],
                "packet_items": manifest.get("packet", {}).get("items"),
                "human_gate": manifest["gate"]["human_gate"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if manifest["status"] == "human_reviews_pending" else 2


if __name__ == "__main__":
    raise SystemExit(main())
