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
NUMBER_RE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?%?(?!\w)", re.UNICODE)
NEGATION_RE = re.compile(
    r"\b(?:no|not|never|neither|without|cannot|can't|don't|doesn't|didn't|"
    r"isn't|aren't|wasn't|weren't|kein(?:e|en|em|er)?|nicht|nie|niemals|ohne|"
    r"non|aucun(?:e)?|jamais)\b",
    re.IGNORECASE | re.UNICODE,
)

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
DEFAULT_MIN_SOURCE_COVERAGE = 0.75
MIN_SINGLE_BULLET_REVIEW_CHARS = 800
SOURCE_NUMERIC_LIST_ITEM_RE = re.compile(
    r"(?m)^[ \t]*(?P<marker>\d+[.)])[ \t]+(?P<content>\S.*)$"
)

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
        re.compile(
            r"\b(?:please\s+)?leave\s+(?:a\s+)?(?:course\s+)?review\b"
            r"|\b(?:please\s+)?write\s+(?:a\s+)?review\s+(?:of|for)\s+"
            r"(?:this|the)\s+(?:course|class|lesson)\b",
            re.I,
        ),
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
    (
        "course_resource_directory",
        re.compile(
            r"\b(?:shared\s+)?google\s+drive\s+(?:directory|folder)\b"
            r"|\baccess\s+the\s+resources\s+for\s+this\s+course\b",
            re.I,
        ),
    ),
    (
        "course_community_promotion",
        re.compile(
            r"\b(?:click\s+here\s+to\s+)?join\s+(?:the\s+)?"
            r"(?:private\s+and\s+exclusive\s+)?(?:online\s+)?"
            r"(?:discord\s+)?community\b",
            re.I,
        ),
    ),
    (
        "course_channel_promotion",
        re.compile(r"\bsubscribe\s+to\s+my\s+(?:[\w-]+\s+)?channel\b", re.I),
    ),
    (
        "course_future_update",
        re.compile(r"\b(?:updates?|new\s+features?)\s+will\s+be\s+ready\s+by\b", re.I),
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
        "source_negation_markers": [],
        "output_negation_markers": [],
        "source_numeric_values": [],
        "output_numeric_values": [],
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
            "source_negation_markers": sorted(
                {match.casefold() for match in NEGATION_RE.findall(source)}
            ),
            "output_negation_markers": sorted(
                {match.casefold() for match in NEGATION_RE.findall(output)}
            ),
            "source_numeric_values": sorted(set(NUMBER_RE.findall(source))),
            "output_numeric_values": sorted(set(NUMBER_RE.findall(output))),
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
    if (
        ratio >= min_support
        and bool(evidence["source_negation_markers"])
        != bool(evidence["output_negation_markers"])
    ):
        flags.append("review_negation_mismatch")
    unexpected_numbers = set(evidence["output_numeric_values"]) - set(
        evidence["source_numeric_values"]
    )
    if ratio >= min_support and unexpected_numbers:
        flags.append("review_numeric_mismatch")
    return flags, evidence


def extractive_source_coverage(
    record: dict[str, Any],
    *,
    min_source_coverage: float = DEFAULT_MIN_SOURCE_COVERAGE,
) -> tuple[list[str], dict[str, Any]]:
    """Check deterministic builder output against its source excerpt.

    This check is intentionally limited to records carrying the builder's
    provenance markers.  It does not reject a separately curated or LLM-
    generated summary merely because that summary is not verbatim.  For a
    deterministic extractive unit, however, every output bullet must occur in
    the source passage and the output must cover a meaningful share of the
    source's content tokens.
    """

    applicable = bool(record.get("source_excerpt_sha256") and record.get("source_locator"))
    result: dict[str, Any] = {
        "method": "deterministic_extractive_source_coverage",
        "applicable": applicable,
        "min_source_coverage": min_source_coverage,
        "source_coverage_ratio": None,
        "output_line_match_ratio": None,
        "source_token_count": 0,
        "output_token_count": 0,
        "unmatched_output_lines": [],
        "output_bullet_count": 0,
        "source_paragraph_count": 0,
        "source_numeric_list_marker_count": 0,
        "missing_source_numeric_list_markers": [],
    }
    if not applicable:
        result["reason"] = "missing_builder_provenance_markers"
        return [], result

    source = source_text_for_record(record)
    output = output_text_for_record(record)
    result["source_paragraph_count"] = len(
        [part for part in re.split(r"\n\s*\n", source) if part.strip()]
    )
    source_tokens = content_tokens(source)
    output_tokens = content_tokens(output)
    result["source_token_count"] = len(source_tokens)
    result["output_token_count"] = len(output_tokens)
    if not source_tokens or not output_tokens:
        result["reason"] = "missing_source_or_output_content_tokens"
        return ["review_extractive_fidelity"], result

    result["source_coverage_ratio"] = round(
        len(source_tokens & output_tokens) / len(source_tokens), 6
    )
    normalized_source = " ".join(source.casefold().split())
    output_lines = []
    bullet_count = 0
    for raw_line in output.splitlines():
        if re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+", raw_line):
            bullet_count += 1
        line = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "", raw_line).strip()
        if line:
            output_lines.append(line)
    result["output_bullet_count"] = bullet_count
    unmatched = [
        line
        for line in output_lines
        if " ".join(line.casefold().split()) not in normalized_source
    ]
    result["unmatched_output_lines"] = unmatched[:20]
    result["output_line_count"] = len(output_lines)
    result["output_line_match_ratio"] = round(
        (len(output_lines) - len(unmatched)) / len(output_lines), 6
    ) if output_lines else 0.0

    source_numeric_items = list(SOURCE_NUMERIC_LIST_ITEM_RE.finditer(source))
    result["source_numeric_list_marker_count"] = len(source_numeric_items)
    output_normalized = " ".join(" ".join(output_lines).casefold().split())
    missing_markers: list[str] = []
    for item in source_numeric_items:
        marker = item.group("marker").casefold()
        content = " ".join(item.group("content").casefold().split())
        # Only assess a marker when its associated source text was actually
        # emitted. This keeps truncation/selection separate from marker
        # fidelity while still catching a dropped ``0.``/``20.`` prefix.
        if content and content in output_normalized:
            if f"{marker} {content}" not in output_normalized:
                missing_markers.append(item.group("marker"))
    result["missing_source_numeric_list_markers"] = missing_markers

    flags: list[str] = []
    if unmatched:
        flags.append("review_extractive_fidelity")
    if missing_markers:
        flags.append("review_source_marker_loss")
    if float(result["source_coverage_ratio"]) < min_source_coverage:
        flags.append("review_source_incomplete")
    if (
        len(output) >= MIN_SINGLE_BULLET_REVIEW_CHARS
        and bullet_count <= 1
        and int(result["source_paragraph_count"]) >= 3
    ):
        flags.append("review_bullet_structure")
    return flags, result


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

