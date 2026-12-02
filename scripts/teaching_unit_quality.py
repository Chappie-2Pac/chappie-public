#!/usr/bin/env python3
"""Small, dependency-free quality helpers for teaching-unit review.

The functions in this module deliberately measure *lexical evidence*, not
semantic entailment.  They are useful for routing records to human review and
for making false acceptance cases visible; they must never be presented as a
proof that a unit is factually correct.
"""

from __future__ import annotations

import re
from typing import Any


TOKEN_RE = re.compile(r"[\w][\w'-]{2,}", re.UNICODE)

# Keep this conservative.  Removing only common function words makes the
# metric useful across the existing English/German source material without
# pretending to be a stemmer or a multilingual semantic model.
STOPWORDS = frozenset(
    {
        "and",
        "the",
        "with",
        "from",
        "that",
        "this",
        "these",
        "those",
        "into",
        "using",
        "used",
        "are",
        "was",
        "were",
        "for",
        "not",
        "der",
        "die",
        "das",
        "und",
        "für",
        "eine",
        "ein",
        "einer",
        "einem",
        "einen",
        "ist",
        "sind",
    }
)

DEFAULT_MIN_OUTPUT_SUPPORT = 0.5

# These are deliberately high-signal course boilerplate phrases.  A generic
# mention of a course or a certification is not enough on its own; routing is
# review-only and never deletes the record.
COURSE_META_PATTERNS = (
    (
        "course_completion_boilerplate",
        re.compile(r"\bcongratulations(?: again)? on completing\b", re.I),
    ),
    (
        "course_enrollment_boilerplate",
        re.compile(r"\b(?:thank you|thanks|congratulations) for enrolling\b", re.I),
    ),
    (
        "course_review_request",
        re.compile(r"\b(?:please )?(?:leave|write) (?:a )?review\b", re.I),
    ),
    (
        "course_cross_sell",
        re.compile(r"\b(?:my|our) (?:other|popular) courses\b", re.I),
    ),
    (
        "course_certificate_boilerplate",
        re.compile(r"\bcertificate of completion\b", re.I),
    ),
    ("course_overview_or_conclusion", re.compile(r"\bcourse (?:overview|conclusion)\b", re.I)),
    ("enrollment_boilerplate", re.compile(r"\bthank you for enrolling\b", re.I)),
    (
        "course_outro_boilerplate",
        re.compile(r"\bcongratulations on reaching the end\b", re.I),
    ),
    (
        "course_recap_boilerplate",
        re.compile(r"\b(let us|let's) (now )?recap what you learned\b", re.I),
    ),
    (
        "course_cross_sell_boilerplate",
        re.compile(r"\bnow you can enroll in other courses\b", re.I),
    ),
    (
        "course_certification_boilerplate",
        re.compile(r"\bcompleting this course brings you\b.*\bcertification\b", re.I | re.S),
    ),
    (
        "course_link_boilerplate",
        re.compile(r"\bclick the link below for a detailed description\b", re.I),
    ),
)


def content_tokens(text: str) -> set[str]:
    """Return unique content tokens for an explainable lexical comparison."""

    if not isinstance(text, str):
        return set()
    return {
        token.lower()
        for token in TOKEN_RE.findall(text)
        if token.lower() not in STOPWORDS
    }


def source_text_for_record(record: dict[str, Any]) -> str:
    """Resolve the best local evidence text available on a unit.

    ``source_text``/``source_content``/``source_excerpt`` are explicit source
    evidence.  For the normal instruction/input/output contract, ``input`` is
    the source excerpt when no separate field exists.
    """

    for key in ("source_text", "source_content", "source_excerpt"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value
    value = record.get("input")
    return value.strip() if isinstance(value, str) else ""


def output_text_for_record(record: dict[str, Any]) -> str:
    value = record.get("output")
    return value.strip() if isinstance(value, str) else ""


def quality_text_for_record(record: dict[str, Any]) -> str:
    """Return the text whose quality is being gated.

    Teaching units have two different text roles: ``input`` is the source
    evidence and ``output`` is the generated answer.  A generic gate must not
    silently use the source as the unit's quality text, otherwise duplicate,
    length and language checks are performed on the wrong side of the pair.
    Records without an instruction/input/output contract retain the historical
    text-field fallback.
    """

    if not isinstance(record, dict):
        return ""
    output = output_text_for_record(record)
    if output and any(
        isinstance(record.get(key), str) and record[key].strip()
        for key in ("input", "source_excerpt", "source_text", "source_content")
    ):
        return output
    for key in ("text", "input", "output", "content", "instruction"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def lexical_support(
    record: dict[str, Any],
    *,
    source_text: str | None = None,
) -> dict[str, Any]:
    """Measure unique output-token coverage by available source evidence.

    A missing source or output makes the measurement inapplicable.  The
    returned ``method`` is intentionally explicit so reports cannot be
    mistaken for a semantic entailment score.
    """

    output = output_text_for_record(record)
    source = source_text if source_text is not None else source_text_for_record(record)
    output_tokens = content_tokens(output)
    source_tokens = content_tokens(source)
    result: dict[str, Any] = {
        "method": "lexical_unique_token_support",
        "applicable": False,
        "support_ratio": None,
        "output_token_count": len(output_tokens),
        "supported_output_token_count": 0,
        "unsupported_output_tokens": sorted(output_tokens),
    }
    if not output_tokens:
        result["reason"] = "missing_output_content_tokens"
        return result
    if not source_tokens:
        result["reason"] = "missing_source_content_tokens"
        return result

    supported = output_tokens & source_tokens
    unsupported = output_tokens - source_tokens
    result.update(
        {
            "applicable": True,
            "support_ratio": round(len(supported) / len(output_tokens), 6),
            "supported_output_token_count": len(supported),
            "unsupported_output_tokens": sorted(unsupported),
            "source_token_count": len(source_tokens),
        }
    )
    return result


def output_grounding_flags(
    record: dict[str, Any],
    *,
    min_support: float = DEFAULT_MIN_OUTPUT_SUPPORT,
    source_text: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Return review flags for weak lexical source support."""

    evidence = lexical_support(record, source_text=source_text)
    if not evidence["applicable"]:
        return [], evidence
    ratio = float(evidence["support_ratio"])
    flags: list[str] = []
    if ratio < min_support:
        flags.append("review_output_grounding")
    if evidence["supported_output_token_count"] == 0:
        flags.append("review_unsubstantiated")
    return flags, evidence


def course_meta_flags(text: str) -> list[str]:
    """Identify high-signal course boilerplate for review-only routing."""

    if not isinstance(text, str) or not text.strip():
        return []
    details = [
        f"review_course_meta_{name}"
        for name, pattern in COURSE_META_PATTERNS
        if pattern.search(text)
    ]
    return ["review_course_meta", *details] if details else []

