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
    return isinstance(dimensions, dict) and all(
        dimensions.get(name) in {"pass", "fail"} for name in REVIEW_DIMENSIONS
    ) and (review["decision"] != "accept" or all(
        dimensions.get(name) == "pass" for name in REVIEW_DIMENSIONS
    ))


def _packet_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_reviews(path: Path, reviewer: str, packet_sha256: str) -> dict[str, dict[str, Any]]:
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
    reviews: dict[str, dict[str, Any]],
    packet_count: int,
) -> None:
    completed = sum(_complete_review(review) for review in reviews.values())
    payload = {
        "schema": "teaching-unit-review-v1",
        "reviewer": reviewer,
        "reviewer_kind": "human_independent",
        "role": "review",
        "rubric_version": "teaching-unit-rubric-v1",
        "packet": str(packet_path),
        "packet_sha256": packet_sha256,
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


def _display_item(index: int, total: int, item: dict[str, Any]) -> None:
    print("\n" + "=" * 78)
    print(f"Unit {index}/{total}: {_record_id(item)}")
    print(f"Quelle: {item.get('source_file') or item.get('source_path') or '-'}")
    source_marker = " [Auszug gekürzt]" if item.get("source_truncated") else ""
    unit_marker = " [Ausgabe gekürzt]" if item.get("unit_truncated") else ""
    print("\n[Quelle/Auszug]" + source_marker + "\n" + str(item.get("source_excerpt") or ""))
    print("\n[Teaching Unit]" + unit_marker + "\n" + str(item.get("unit_output") or ""))


def review_packet(
    packet_path: Path,
    output_path: Path,
    *,
    reviewer: str,
    limit: int = 0,
) -> dict[str, Any]:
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
    reviews = _load_reviews(output_path, reviewer, packet_sha256)
    unknown = sorted(set(reviews) - set(ids))
    if unknown:
        raise ValueError(f"Review output contains ids not present in packet: {unknown[:5]}")
    _write_reviews(
        output_path,
        packet_path=packet_path,
        reviewer=reviewer,
        packet_sha256=packet_sha256,
        reviews=reviews,
        packet_count=len(items),
    )

    completed_this_session = 0
    interrupted = False
    for index, item in enumerate(items, start=1):
        record_id = _record_id(item)
        if _complete_review(reviews.get(record_id)):
            continue
        if limit and completed_this_session >= limit:
            break
        _display_item(index, len(items), item)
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

        dimensions: dict[str, str] = {}
        for name in REVIEW_DIMENSIONS:
            while True:
                value = _ask(f"{name} [p=pass, f=fail, q=save+quit]: ")
                if value is None or value.casefold() == "q":
                    interrupted = True
                    break
                if value.casefold() in _DIMENSIONS:
                    dimensions[name] = _DIMENSIONS[value.casefold()]
                    break
                print("Ungültig: bitte p, f oder q eingeben.")
            if interrupted:
                break
        if interrupted:
            break
        if decision == "accept" and any(value == "fail" for value in dimensions.values()):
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
        notes = _ask("Notiz (optional): ")
        if notes is None or notes.casefold() == "q":
            interrupted = True
            break
        reviews[record_id] = {
            "decision": decision,
            "dimensions": dimensions,
            "notes": notes,
            "reviewer": reviewer,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }
        completed_this_session += 1
        _write_reviews(
            output_path,
            packet_path=packet_path,
            reviewer=reviewer,
            packet_sha256=packet_sha256,
            reviews=reviews,
            packet_count=len(items),
        )
        print(f"Gespeichert: {completed_this_session} neue Unit(s) in {output_path}")

    _write_reviews(
        output_path,
        packet_path=packet_path,
        reviewer=reviewer,
        packet_sha256=packet_sha256,
        reviews=reviews,
        packet_count=len(items),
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
        review_packet(args.input, args.output, reviewer=args.reviewer.strip(), limit=args.limit)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"review_teaching_packet: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("review_teaching_packet: interrupted; saved checkpoint remains valid", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
