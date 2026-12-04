#!/usr/bin/env python3
"""Interactively review a Teaching-Unit packet without promoting any data.

The command writes a reviewer-specific JSON map after every completed unit.
It deliberately has no automatic accept/reject path: every decision and all
five rubric dimensions must be entered explicitly.  The resulting file can be
passed directly to ``evaluate_review_agreement.py``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.llm_review_teaching_packet import (
    ReviewDataError,
    _load_full_records,
)
from scripts.review_provenance import (
    ATTESTATION_VERSION,
    attestation_digest,
    new_session_id,
    parse_timestamp,
    review_label_digest,
)


REVIEW_DIMENSIONS = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
_DECISIONS = {"a": "accept", "r": "reject"}
_DIMENSIONS = {"p": "pass", "f": "fail"}


def _record_id(item: dict[str, Any]) -> str:
    return str(item.get("id") or item.get("unit_id") or "").strip()


def _complete_review(review: object) -> bool:
    if not isinstance(review, dict) or review.get("decision") not in {"accept", "reject"}:
        return False
    dimensions = review.get("dimensions")
    if not isinstance(dimensions, dict) or not all(
        dimensions.get(name) in {"pass", "fail"} for name in REVIEW_DIMENSIONS
    ):
        return False
    if review["decision"] == "accept" and any(
        value == "fail" for value in dimensions.values()
    ):
        return False
    if review["decision"] == "reject" and not any(
        value == "fail" for value in dimensions.values()
    ):
        return False
    evidence_truncated = review.get("evidence_truncated")
    if review["decision"] == "accept" and isinstance(evidence_truncated, dict) and any(
        evidence_truncated.get(name) is True for name in ("source", "unit")
    ):
        return False
    return review["decision"] != "accept" or all(
        dimensions.get(name) == "pass" for name in REVIEW_DIMENSIONS
    )


def _ask_dimensions() -> tuple[dict[str, str], bool]:
    dimensions: dict[str, str] = {}
    for name in REVIEW_DIMENSIONS:
        while True:
            value = _ask(f"{name} [p=pass, f=fail, q=save+quit]: ")
            if value is None or value.casefold() == "q":
                return dimensions, True
            if value.casefold() in _DIMENSIONS:
                dimensions[name] = _DIMENSIONS[value.casefold()]
                break
            print("Ungültig: bitte p, f oder q eingeben.")
    return dimensions, False


def _packet_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(str(item) for item in value if isinstance(item, (str, int, float)))
    return ""


def _human_evidence(
    item: dict[str, Any],
    record: dict[str, Any] | None,
) -> tuple[str, str, bool, bool, str]:
    """Return review evidence while preserving truncation as an explicit risk.

    The automated reviewer intentionally leaves truncated evidence pending. A
    human reviewer can still inspect the available full record, but must not be
    allowed to accept it as complete; the caller enforces that policy after the
    rubric dimensions are entered.
    """

    if record is None:
        source = _text(item.get("source_excerpt"))
        output = _text(item.get("unit_output"))
        source_truncated = bool(item.get("source_truncated"))
        unit_truncated = bool(item.get("unit_truncated"))
        origin = "packet_excerpt"
    else:
        packet_hash = str(item.get("source_sha256") or "").strip()
        record_hash = str(record.get("source_sha256") or "").strip()
        if packet_hash and record_hash != packet_hash:
            raise ReviewDataError("source_sha256 differs between packet and full record")
        source = _text(record.get("input") or record.get("source_excerpt") or record.get("source_text"))
        output = _text(record.get("output") or record.get("unit_output") or record.get("text"))
        packet_source = _text(item.get("source_excerpt"))
        packet_output = _text(item.get("unit_output"))
        if packet_source and not source.startswith(packet_source):
            raise ReviewDataError("full source does not contain the packet excerpt prefix")
        if packet_output and not output.startswith(packet_output):
            raise ReviewDataError("full output does not contain the packet excerpt prefix")
        source_truncated = bool(record.get("input_truncated") or record.get("source_truncated"))
        unit_truncated = bool(record.get("output_truncated") or record.get("unit_truncated"))
        origin = "full_jsonl_record"
    if not source or not output:
        raise ReviewDataError("source or unit output is empty")
    return source, output, source_truncated, unit_truncated, origin


def _load_reviews(
    path: Path,
    reviewer: str,
    packet_sha256: str,
    records_sha256: str | None,
) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Review output must be a JSON object: {path}")
    if payload.get("schema") != "teaching-unit-review-v1":
        raise ValueError(f"Review output has an unsupported schema: {path}")
    stored_reviewer = payload.get("reviewer")
    if not str(stored_reviewer or "").strip():
        raise ValueError(f"Review output has no reviewer identity: {path}")
    if str(stored_reviewer).strip() != reviewer:
        raise ValueError(
            f"Review file belongs to reviewer {stored_reviewer!r}, not {reviewer!r}: {path}"
        )
    stored_packet_sha256 = payload.get("packet_sha256")
    if stored_packet_sha256 != packet_sha256:
        raise ValueError(f"Review output is bound to a different packet: {path}")
    stored_records_sha256 = payload.get("records_sha256")
    if records_sha256 and stored_records_sha256 != records_sha256:
        if stored_records_sha256 is None and not payload.get("reviews"):
            pass
        else:
            raise ValueError(f"Review output is bound to a different records file: {path}")
    if not records_sha256 and stored_records_sha256:
        raise ValueError(f"Review output requires its original full records file: {path}")
    reviews = payload.get("reviews", payload)
    if not isinstance(reviews, dict):
        raise ValueError(f"Review output must contain an object named 'reviews': {path}")
    reviewer_kind = str(payload.get("reviewer_kind") or "").strip()
    if reviewer_kind and reviewer_kind != "human_independent":
        raise ValueError(
            "An automated or unknown review file cannot be resumed by the interactive reviewer; "
            f"start a new output file: {path}"
        )
    if reviews and reviewer_kind != "human_independent":
        raise ValueError(
            "A non-human or legacy review file cannot be resumed by the interactive reviewer; "
            f"start a new output file: {path}"
        )
    normalized: dict[str, dict[str, Any]] = {}
    for record_id, review in reviews.items():
        clean_id = str(record_id).strip()
        if not clean_id:
            raise ValueError(f"Review output contains an empty id: {path}")
        if clean_id in normalized:
            raise ValueError(f"Review output contains duplicate normalized ids: {path}")
        if not isinstance(review, dict):
            raise ValueError(f"Review output contains a non-object review: {path}")
        normalized[clean_id] = review
    return normalized


def _write_reviews(
    path: Path,
    *,
    packet_path: Path,
    reviewer: str,
    packet_sha256: str,
    records_path: Path | None,
    records_sha256: str | None,
    reviews: dict[str, dict[str, Any]],
    packet_count: int,
    review_session_id: str,
    review_started_at: str,
    review_attestation_sha256: str,
) -> None:
    completed = sum(_complete_review(review) for review in reviews.values())
    payload = {
        "schema": "teaching-unit-review-v1",
        "reviewer": reviewer,
        "reviewer_kind": "human_independent",
        "role": "review",
        "review_attestation_version": ATTESTATION_VERSION,
        "review_session_id": review_session_id,
        "review_started_at": review_started_at,
        "review_attestation_sha256": review_attestation_sha256,
        "review_content_sha256": review_label_digest(reviews),
        "rubric_version": "teaching-unit-rubric-v1",
        "packet": str(packet_path),
        "packet_sha256": packet_sha256,
        "records": str(records_path) if records_path else None,
        "records_sha256": records_sha256,
        "evidence_mode": "full_jsonl_record" if records_path else "packet_excerpt",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "packet_items": packet_count,
        "reviewed_items": completed,
        "pending_items": max(0, packet_count - completed),
        "review_dimensions": list(REVIEW_DIMENSIONS),
        "reviews": reviews,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _ask(prompt: str) -> str | None:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\n[Eingabe beendet; Zwischenstand bleibt gespeichert.]", file=sys.stderr)
        return None


def _display_item(
    index: int,
    total: int,
    item: dict[str, Any],
    *,
    source: str,
    output: str,
    source_truncated: bool,
    unit_truncated: bool,
    evidence_mode: str,
) -> None:
    print("\n" + "=" * 78)
    print(f"Unit {index}/{total}: {_record_id(item)}")
    print(f"Quelle: {item.get('source_file') or item.get('source_path') or '-'}")
    source_marker = " [Quelle ist als gekürzt markiert; Vollständigkeit nicht abnehmbar]" if source_truncated else ""
    unit_marker = " [Ausgabe ist als gekürzt markiert; Vollständigkeit nicht abnehmbar]" if unit_truncated else ""
    print(f"\n[Evidenz: {evidence_mode}]")
    print("\n[Quelle/Volltext]" + source_marker + "\n" + source)
    print("\n[Teaching Unit/Volltext]" + unit_marker + "\n" + output)


def review_packet(
    packet_path: Path,
    output_path: Path,
    *,
    reviewer: str,
    limit: int = 0,
    records_path: Path | None = None,
    attestation: str | None = None,
) -> dict[str, Any]:
    if not str(attestation or "").strip():
        raise ValueError(
            "an explicit reviewer attestation is required; pass --attestation "
            "without storing the phrase in the review file"
        )
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    if not isinstance(packet, dict) or packet.get("schema") != "teaching-unit-review-v1":
        raise ValueError("Packet must use schema teaching-unit-review-v1")
    if not isinstance(packet.get("items"), list):
        raise ValueError("Packet must be a JSON object with an 'items' list")
    if any(not isinstance(item, dict) for item in packet["items"]):
        raise ValueError("Packet contains a non-object item")
    items = list(packet["items"])
    ids = [_record_id(item) for item in items]
    if any(not record_id for record_id in ids):
        raise ValueError("Every packet item needs an id")
    if len(set(ids)) != len(ids):
        raise ValueError("Packet contains duplicate ids")

    packet_sha256 = _packet_sha256(packet_path)
    existing_session: dict[str, Any] = {}
    if output_path.exists():
        try:
            existing_payload = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"review output cannot be resumed: {exc}") from exc
        if isinstance(existing_payload, dict):
            existing_session = existing_payload
    review_session_id = str(existing_session.get("review_session_id") or "").strip().casefold()
    if not review_session_id:
        review_session_id = new_session_id()
    review_started_at = str(existing_session.get("review_started_at") or "").strip()
    if not review_started_at:
        review_started_at = datetime.now(timezone.utc).isoformat()
    elif parse_timestamp(review_started_at) is None:
        raise ValueError("review output has an invalid review_started_at")
    review_attestation_sha256 = attestation_digest(
        packet_sha256=packet_sha256,
        reviewer=reviewer,
        session_id=review_session_id,
        attestation=str(attestation),
    )
    stored_attestation = str(existing_session.get("review_attestation_sha256") or "").strip().casefold()
    if stored_attestation and stored_attestation != review_attestation_sha256:
        raise ValueError("review output was created with a different reviewer attestation")
    if existing_session.get("reviewer_kind") not in (None, "human_independent"):
        raise ValueError(
            "A non-human or legacy review file cannot be resumed by the interactive reviewer; "
            f"start a new output file: {output_path}"
        )
    if existing_session and not stored_attestation:
        raise ValueError("review output has no resumable reviewer attestation")
    records: dict[str, dict[str, Any]] = {}
    records_sha256: str | None = None
    hydrated_evidence: dict[str, tuple[str, str, bool, bool, str]] = {}
    if records_path:
        try:
            records, records_sha256 = _load_full_records(records_path, set(ids))
            packet_input_sha256 = str(packet.get("input_sha256") or "").strip()
            if not packet_input_sha256:
                raise ReviewDataError(
                    "packet has no input_sha256; rebuild it before a full-evidence review"
                )
            if records_sha256 != packet_input_sha256:
                raise ReviewDataError("full records hash differs from packet input_sha256")
            missing = sorted(set(ids) - set(records))
            if missing:
                raise ReviewDataError(
                    f"full records file is missing packet ids: {missing[:5]}"
                )
            for item in items:
                record_id = _record_id(item)
                source, output, source_truncated, unit_truncated, evidence_mode = _human_evidence(
                    item,
                    records[record_id],
                )
                hydrated_evidence[record_id] = (
                    source,
                    output,
                    source_truncated,
                    unit_truncated,
                    evidence_mode,
                )
        except ReviewDataError as exc:
            raise ValueError(str(exc)) from exc

    reviews = _load_reviews(output_path, reviewer, packet_sha256, records_sha256)
    unknown = sorted(set(reviews) - set(ids))
    if unknown:
        raise ValueError(f"Review output contains ids not present in packet: {unknown[:5]}")
    _write_reviews(
        output_path,
        packet_path=packet_path,
        reviewer=reviewer,
        packet_sha256=packet_sha256,
        records_path=records_path,
        records_sha256=records_sha256,
        reviews=reviews,
        packet_count=len(items),
        review_session_id=review_session_id,
        review_started_at=review_started_at,
        review_attestation_sha256=review_attestation_sha256,
    )

    completed_this_session = 0
    interrupted = False
    for index, item in enumerate(items, start=1):
        record_id = _record_id(item)
        if _complete_review(reviews.get(record_id)):
            continue
        if limit and completed_this_session >= limit:
            break
        if records_path:
            source, output, source_truncated, unit_truncated, evidence_mode = hydrated_evidence[record_id]
        else:
            try:
                source, output, source_truncated, unit_truncated, evidence_mode = _human_evidence(item, None)
            except ReviewDataError as exc:
                raise ValueError(f"{record_id}: {exc}") from exc
        _display_item(
            index,
            len(items),
            item,
            source=source,
            output=output,
            source_truncated=source_truncated,
            unit_truncated=unit_truncated,
            evidence_mode=evidence_mode,
        )
        while True:
            raw_choice = _ask("Entscheidung [a=accept, r=reject, s=skip, q=save+quit]: ")
            choice = raw_choice.casefold() if raw_choice is not None else None
            if choice is None or choice == "q":
                interrupted = True
                break
            if choice == "s":
                break
            if choice in _DECISIONS:
                decision = _DECISIONS[choice]
                break
            print("Ungültig: bitte a, r, s oder q eingeben.")
        if interrupted:
            break
        if choice == "s":
            continue

        dimensions, interrupted = _ask_dimensions()
        if interrupted:
            break
        while True:
            failed_dimensions = [
                name for name, value in dimensions.items() if value == "fail"
            ]
            if decision == "accept" and failed_dimensions:
                print("Accept ist mit einer fehlgeschlagenen Rubrikdimension nicht zulässig.")
                while True:
                    correction = _ask("Bitte r=reject oder q=save+quit eingeben: ")
                    if correction is None or correction.casefold() == "q":
                        interrupted = True
                        break
                    if correction.casefold() == "r":
                        decision = "reject"
                        break
                    print("Ungültig: bitte r oder q eingeben.")
                if interrupted:
                    break
                continue
            if decision == "reject" and not failed_dimensions:
                print("Reject benötigt mindestens eine fehlgeschlagene Rubrikdimension.")
                while True:
                    correction = _ask(
                        "Bitte d=Dimensionen erneut, a=accept oder q=save+quit eingeben: "
                    )
                    if correction is None or correction.casefold() == "q":
                        interrupted = True
                        break
                    if correction.casefold() == "a":
                        decision = "accept"
                        break
                    if correction.casefold() == "d":
                        dimensions, interrupted = _ask_dimensions()
                        break
                    print("Ungültig: bitte d, a oder q eingeben.")
                if interrupted:
                    break
                continue
            break
        if interrupted:
            break
        if decision == "accept" and (source_truncated or unit_truncated):
            print(
                "Accept ist mit gekürzter Quelle/Ausgabe nicht zulässig; "
                "die Unit muss als reject bewertet werden."
            )
            while True:
                correction = _ask("Bitte r=reject oder q=save+quit eingeben: ")
                if correction is None or correction.casefold() == "q":
                    interrupted = True
                    break
                if correction.casefold() == "r":
                    decision = "reject"
                    break
                print("Ungültig: bitte r oder q eingeben.")
        if interrupted:
            break
        notes = _ask("Notiz (optional): ")
        if notes is None or notes.casefold() == "q":
            interrupted = True
            break
        reviews[record_id] = {
            "decision": decision,
            "dimensions": dimensions,
            "notes": notes,
            "evidence_mode": evidence_mode,
            "evidence_truncated": {
                "source": source_truncated,
                "unit": unit_truncated,
            },
            "reviewer": reviewer,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }
        completed_this_session += 1
        _write_reviews(
            output_path,
            packet_path=packet_path,
            reviewer=reviewer,
            packet_sha256=packet_sha256,
            records_path=records_path,
            records_sha256=records_sha256,
            reviews=reviews,
            packet_count=len(items),
            review_session_id=review_session_id,
            review_started_at=review_started_at,
            review_attestation_sha256=review_attestation_sha256,
        )
        print(f"Gespeichert: {completed_this_session} neue Unit(s) in {output_path}")

    _write_reviews(
        output_path,
        packet_path=packet_path,
        reviewer=reviewer,
        packet_sha256=packet_sha256,
        records_path=records_path,
        records_sha256=records_sha256,
        reviews=reviews,
        packet_count=len(items),
        review_session_id=review_session_id,
        review_started_at=review_started_at,
        review_attestation_sha256=review_attestation_sha256,
    )
    result = {
        "output": str(output_path),
        "reviewer": reviewer,
        "packet_items": len(items),
        "reviewed_items": sum(_complete_review(review) for review in reviews.values()),
        "pending_items": sum(not _complete_review(reviews.get(record_id)) for record_id in ids),
        "interrupted": interrupted,
    }
    print(json.dumps(result, ensure_ascii=False))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Pending teaching-unit packet JSON")
    parser.add_argument("--output", type=Path, required=True, help="Reviewer-specific JSON output")
    parser.add_argument("--reviewer", required=True, help="Stable reviewer identifier")
    parser.add_argument(
        "--attestation",
        required=True,
        help=(
            "Operator-entered reviewer attestation. It is bound to the packet "
            "and session but the phrase itself is never written to disk."
        ),
    )
    parser.add_argument(
        "--records",
        type=Path,
        help=(
            "Full quality-filtered JSONL for the packet; recommended for a gold gate. "
            "The file is hash-bound and every packet prefix is verified."
        ),
    )
    parser.add_argument("--limit", type=int, default=0, help="Maximum new units this session; 0 means all")
    args = parser.parse_args(argv)
    if not args.reviewer.strip():
        parser.error("--reviewer must not be empty")
    if args.limit < 0:
        parser.error("--limit must be non-negative")
    try:
        if args.input.expanduser().resolve() == args.output.expanduser().resolve():
            parser.error("--input and --output must be different files")
    except OSError:
        parser.error("--input and --output paths could not be resolved")
    try:
        review_packet(
            args.input,
            args.output,
            reviewer=args.reviewer.strip(),
            limit=args.limit,
            records_path=args.records,
            attestation=args.attestation,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"review_teaching_packet: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("review_teaching_packet: interrupted; saved checkpoint remains valid", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
