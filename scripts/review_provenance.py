"""Shared provenance checks for the semantic review gate.

The fields in this module are an operational attestation boundary, not a
cryptographic proof of a person's identity.  They make the review workflow
replayable, prevent accidental/casual copying of one review into both slots,
and give the release audit a verifiable session and ordering trail.  A
deployment that needs legal identity proof must add an externally trusted
signature system; Chappie must not pretend that a JSON string proves that.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Iterable
from uuid import uuid4


ATTESTATION_VERSION = "review-session-v1"
SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def new_session_id() -> str:
    return uuid4().hex


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def attestation_digest(
    *,
    packet_sha256: str,
    reviewer: str,
    session_id: str,
    attestation: str,
) -> str:
    """Bind an operator-entered attestation to one packet and one session."""

    material = "\0".join(
        (
            ATTESTATION_VERSION,
            packet_sha256.strip().casefold(),
            reviewer.strip(),
            session_id.strip().casefold(),
            attestation.strip(),
        )
    )
    return sha256_hex(material)


def parse_timestamp(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def validate_review_session(
    metadata: dict[str, Any],
    *,
    label: str,
    expected_packet_sha256: str | None = None,
    require_human: bool = True,
) -> list[dict[str, Any]]:
    """Validate the non-semantic provenance contract for one review file."""

    errors: list[dict[str, Any]] = []
    session_id = str(metadata.get("review_session_id") or "").strip().casefold()
    if not SESSION_ID_RE.fullmatch(session_id):
        errors.append({
            "kind": "review_session_id_invalid",
            "reviewer": label,
        })
    if metadata.get("review_attestation_version") != ATTESTATION_VERSION:
        errors.append({
            "kind": "review_attestation_version_invalid",
            "reviewer": label,
        })
    digest = str(metadata.get("review_attestation_sha256") or "").strip().casefold()
    if not SHA256_RE.fullmatch(digest):
        errors.append({
            "kind": "review_attestation_missing_or_invalid",
            "reviewer": label,
        })
    started = parse_timestamp(metadata.get("review_started_at"))
    if started is None:
        errors.append({
            "kind": "review_started_at_invalid",
            "reviewer": label,
        })
    if expected_packet_sha256 and metadata.get("packet_sha256") != expected_packet_sha256:
        errors.append({
            "kind": "review_packet_hash_mismatch",
            "reviewer": label,
        })
    if require_human and metadata.get("reviewer_kind") != "human_independent":
        errors.append({
            "kind": "reviewer_not_human_independent",
            "reviewer": label,
            "reviewer_kind": metadata.get("reviewer_kind"),
        })
    return errors


def validate_review_pair(
    metadata_a: dict[str, Any],
    metadata_b: dict[str, Any],
    *,
    packet_sha256: str | None = None,
    require_human: bool = True,
) -> list[dict[str, Any]]:
    """Check that two submitted sessions are operationally independent."""

    errors = [
        *validate_review_session(
            metadata_a,
            label="a",
            expected_packet_sha256=packet_sha256,
            require_human=require_human,
        ),
        *validate_review_session(
            metadata_b,
            label="b",
            expected_packet_sha256=packet_sha256,
            require_human=require_human,
        ),
    ]
    session_a = str(metadata_a.get("review_session_id") or "").strip().casefold()
    session_b = str(metadata_b.get("review_session_id") or "").strip().casefold()
    if session_a and session_a == session_b:
        errors.append({"kind": "review_session_not_independent", "reviewer": "a,b"})
    attestation_a = str(metadata_a.get("review_attestation_sha256") or "").strip().casefold()
    attestation_b = str(metadata_b.get("review_attestation_sha256") or "").strip().casefold()
    if attestation_a and attestation_a == attestation_b:
        errors.append({"kind": "review_attestation_not_independent", "reviewer": "a,b"})
    return errors


def validate_control_gold_metadata(
    metadata: dict[str, Any],
    *,
    expected_packet_sha256: str | None = None,
    expected_records_sha256: str | None = None,
    reviewer_metadata: Iterable[dict[str, Any]] = (),
    require_human: bool = True,
) -> list[dict[str, Any]]:
    """Validate control-gold provenance and its ordering relative to reviews."""

    errors: list[dict[str, Any]] = []
    if metadata.get("control_gold_author_kind") != "human_independent":
        errors.append({"kind": "control_gold_author_not_human_independent"})
    author = str(metadata.get("control_gold_author") or "").strip()
    if not author:
        errors.append({"kind": "control_gold_author_missing"})
    digest = str(metadata.get("control_gold_attestation_sha256") or "").strip().casefold()
    if not SHA256_RE.fullmatch(digest):
        errors.append({"kind": "control_gold_attestation_missing_or_invalid"})
    created = parse_timestamp(metadata.get("control_gold_created_at"))
    if created is None:
        errors.append({"kind": "control_gold_created_at_invalid"})
    if expected_packet_sha256 and metadata.get("packet_sha256") != expected_packet_sha256:
        errors.append({"kind": "control_gold_packet_hash_mismatch"})
    if expected_records_sha256 and metadata.get("records_sha256") != expected_records_sha256:
        errors.append({"kind": "control_gold_records_hash_mismatch"})
    reviewer_names = {
        str(item.get("reviewer") or "").strip()
        for item in reviewer_metadata
        if str(item.get("reviewer") or "").strip()
    }
    if author and author in reviewer_names:
        errors.append({"kind": "control_gold_author_not_independent", "author": author})
    if created is not None:
        for index, review in enumerate(reviewer_metadata):
            started = parse_timestamp(review.get("review_started_at"))
            if started is not None and created >= started:
                errors.append({
                    "kind": "control_gold_created_after_review_started",
                    "reviewer": str(review.get("reviewer") or index),
                })
    if not require_human:
        # Diagnostics may inspect a control file without asserting its human
        # provenance; the structural label checks still run elsewhere.
        errors = [
            error for error in errors
            if error["kind"] in {
                "control_gold_packet_hash_mismatch",
                "control_gold_records_hash_mismatch",
            }
        ]
    return errors


def review_label_digest(reviews: dict[str, dict[str, Any]]) -> str:
    """Return a stable digest of decisions/dimensions, excluding metadata."""

    canonical = {
        str(record_id): {
            "decision": review.get("decision"),
            "dimensions": {
                str(name): value
                for name, value in sorted((review.get("dimensions") or {}).items())
            },
        }
        for record_id, review in sorted(reviews.items())
        if isinstance(review, dict)
    }
    return sha256_hex(json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def validate_review_content(
    metadata: dict[str, Any],
    reviews: dict[str, dict[str, Any]],
    *,
    label: str,
) -> list[dict[str, Any]]:
    """Bind the stored session metadata to the exact decision content."""

    stored = str(metadata.get("review_content_sha256") or "").strip().casefold()
    if not SHA256_RE.fullmatch(stored):
        return [{"kind": "review_content_hash_missing_or_invalid", "reviewer": label}]
    actual = review_label_digest(reviews)
    if stored != actual:
        return [
            {
                "kind": "review_content_hash_mismatch",
                "reviewer": label,
                "expected": stored,
                "actual": actual,
            }
        ]
    return []


def validate_review_entries(
    reviews: dict[str, dict[str, Any]],
    *,
    reviewer: str,
    label: str,
) -> list[dict[str, Any]]:
    """Require every completed item to carry the session's reviewer identity."""

    errors: list[dict[str, Any]] = []
    for record_id, review in reviews.items():
        if not isinstance(review, dict):
            continue
        if str(review.get("reviewer") or "").strip() != reviewer:
            errors.append({
                "kind": "review_entry_reviewer_mismatch",
                "reviewer": label,
                "id": record_id,
            })
        if parse_timestamp(review.get("reviewed_at")) is None:
            errors.append({
                "kind": "review_entry_timestamp_invalid",
                "reviewer": label,
                "id": record_id,
            })
    return errors
