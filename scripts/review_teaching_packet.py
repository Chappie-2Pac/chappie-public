#!/usr/bin/env python3
"""Interactively review a Teaching-Unit packet without promoting any data.

The command writes a reviewer-specific JSON map after every completed unit.
It deliberately has no automatic accept/reject path: every decision and all
five rubric dimensions must be entered explicitly.  The resulting file can be
passed directly to ``evaluate_review_agreement.py``.
"""

from __future__ import annotations

import argparse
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
    )


def _load_reviews(path: Path, reviewer: str) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Review output must be a JSON object: {path}")
    stored_reviewer = payload.get("reviewer")
    if stored_reviewer and str(stored_reviewer) != reviewer:
        raise ValueError(
            f"Review file belongs to reviewer {stored_reviewer!r}, not {reviewer!r}: {path}"
        )
    reviews = payload.get("reviews", payload)
    if not isinstance(reviews, dict):
        raise ValueError(f"Review output must contain an object named 'reviews': {path}")
    return {
        str(record_id): review
        for record_id, review in reviews.items()
        if isinstance(review, dict)
    }


def _write_reviews(
    path: Path,
    *,
    packet_path: Path,
    reviewer: str,
    reviews: dict[str, dict[str, Any]],
    packet_count: int,
) -> None:
    completed = sum(_complete_review(review) for review in reviews.values())
    payload = {
        "schema": "teaching-unit-review-v1",
        "reviewer": reviewer,
        "packet": str(packet_path),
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
    except EOFError:
        print("\n[Eingabe beendet; Zwischenstand bleibt gespeichert.]", file=sys.stderr)
        return None


def _display_item(index: int, total: int, item: dict[str, Any]) -> None:
    print("\n" + "=" * 78)
    print(f"Unit {index}/{total}: {_record_id(item)}")
    print(f"Rolle: {item.get('sample_role', 'review')} | Quelle: {item.get('source_file') or item.get('source_path') or '-'}")
    flags = item.get("quality_flags") or []
    print(f"Flags: {', '.join(str(flag) for flag in flags) if flags else '-'}")
    print("\n[Quelle/Auszug]\n" + str(item.get("source_excerpt") or ""))
    print("\n[Teaching Unit]\n" + str(item.get("unit_output") or ""))


def review_packet(
    packet_path: Path,
    output_path: Path,
    *,
    reviewer: str,
    limit: int = 0,
) -> dict[str, Any]:
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    if not isinstance(packet, dict) or not isinstance(packet.get("items"), list):
        raise ValueError("Packet must be a JSON object with an 'items' list")
    items = [item for item in packet["items"] if isinstance(item, dict)]
    ids = [_record_id(item) for item in items]
    if any(not record_id for record_id in ids):
        raise ValueError("Every packet item needs an id")
    if len(set(ids)) != len(ids):
        raise ValueError("Packet contains duplicate ids")

    reviews = _load_reviews(output_path, reviewer)
    unknown = sorted(set(reviews) - set(ids))
    if unknown:
        raise ValueError(f"Review output contains ids not present in packet: {unknown[:5]}")
    _write_reviews(
        output_path,
        packet_path=packet_path,
        reviewer=reviewer,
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
        notes = _ask("Notiz (optional): ")
        if notes is None:
            notes = ""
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
            reviews=reviews,
            packet_count=len(items),
        )
        print(f"Gespeichert: {completed_this_session} neue Unit(s) in {output_path}")

    _write_reviews(
        output_path,
        packet_path=packet_path,
        reviewer=reviewer,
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
        review_packet(args.input, args.output, reviewer=args.reviewer.strip(), limit=args.limit)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"review_teaching_packet: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
