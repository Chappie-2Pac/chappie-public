#!/usr/bin/env python3
"""Read-only quality report for teaching-unit JSONL files.

This deliberately reports suspected damage instead of deleting records. Repair belongs in a
separate, reviewable step so a curator can compare the original and repaired material.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

try:  # direct script execution
    from teaching_unit_quality import DEFAULT_MIN_OUTPUT_SUPPORT, output_grounding_flags
except ImportError:  # package import from the repository root
    from .teaching_unit_quality import DEFAULT_MIN_OUTPUT_SUPPORT, output_grounding_flags


TRAILING_MARKER_RE = re.compile(r"(?:\.\.\.|…|\[(?:cut|truncated|abgeschnitten)\])\s*$", re.I)
TOKEN_RE = re.compile(r"[\w][\w'-]{2,}", re.UNICODE)
STOPWORDS = {"and", "the", "with", "from", "that", "this", "der", "die", "das", "und", "für", "ein", "eine"}
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate teaching-unit JSONL without modifying it.")
    parser.add_argument("--input", required=True, help="Teaching-unit JSONL")
    parser.add_argument("--report", required=True, help="JSON report output")
    parser.add_argument("--source-root", help="Optional local root for source-file checks")
    parser.add_argument("--min-source-overlap", type=float, default=0.08)
    parser.add_argument(
        "--min-output-support",
        type=float,
        default=DEFAULT_MIN_OUTPUT_SUPPORT,
        help=(
            "Minimum unique output-token support from the source before review "
            "(lexical evidence only; not semantic entailment)"
        ),
    )
    return parser.parse_args()


def _tokens(text: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(text) if token.lower() not in STOPWORDS}


def _schema_name(record: dict[str, Any]) -> str:
    if isinstance(record.get("text"), str):
        return "text"
    if any(key in record for key in ("instruction", "input", "output")):
        return "instruction_input_output"
    if any(key in record for key in ("type", "topic", "core_idea")):
        return "structured"
    return "unknown"


def _structured_points(record: dict[str, Any]) -> str:
    raw = record.get("key_points")
    if isinstance(raw, list):
        return "\n".join(str(item).strip() for item in raw if str(item).strip())
    if isinstance(raw, str):
        return raw.strip()
    return ""


def _record_input(record: dict[str, Any], schema: str) -> str:
    if schema == "text":
        return str(record.get("text") or "").strip()
    if schema == "instruction_input_output":
        return str(record.get("input") or "").strip()
    if schema == "structured":
        return str(record.get("source_excerpt") or record.get("core_idea") or "").strip()
    return ""


def _record_output(record: dict[str, Any], schema: str) -> str:
    if schema == "text":
        return str(record.get("text") or "").strip()
    if schema == "instruction_input_output":
        return str(record.get("output") or "").strip()
    if schema == "structured":
        parts = [
            str(record.get("core_idea") or "").strip(),
            str(record.get("why_it_matters") or "").strip(),
            _structured_points(record),
        ]
        return "\n".join(part for part in parts if part)
    return ""


def _required_fields(record: dict[str, Any], schema: str) -> list[str]:
    if schema == "text":
        return ["text"]
    if schema == "instruction_input_output":
        return ["instruction", "input", "output"]
    if schema == "structured":
        return ["type", "topic", "core_idea"]
    return []


def _resolve_source_file(record: dict[str, Any], source_root: Path | None) -> tuple[Path | None, str | None]:
    raw_path = record.get("source_path") or record.get("source")
    if isinstance(raw_path, dict):
        raw_path = raw_path.get("path") or raw_path.get("file")
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, "missing_reference"
    raw_candidate = Path(raw_path)
    candidates = [raw_candidate]
    # Without an explicit source root, a relative path is metadata only.  Do
    # not turn that portability case into a false missing-source failure; the
    # caller can request actual source verification with --source-root.
    if source_root is None and not raw_candidate.is_absolute():
        return (raw_candidate, None) if raw_candidate.is_file() else (None, None)
    if source_root is not None and not raw_candidate.is_absolute():
        candidates.insert(0, source_root / raw_candidate)
    # Older exports retain absolute paths from another machine while the
    # project keeps normalized extracted files under source_root.  Resolve by
    # the explicit source_file/basename and common extracted-text suffixes,
    # but still report missing evidence when none of these candidates exists.
    names = [record.get("source_file"), raw_candidate.name]
    for raw_name in names:
        if not isinstance(raw_name, str) or not raw_name.strip():
            continue
        if source_root is not None:
            base = source_root / raw_name
            candidates.extend([base, base.with_suffix(".txt"), base.with_suffix(".md")])
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen or not candidate.is_file():
            continue
        seen.add(candidate)
        return candidate, None
    return None, "missing_file"


def _source_text(record: dict[str, Any], source_root: Path | None) -> tuple[str, str | None, str | None]:
    resolved_path, source_error = _resolve_source_file(record, source_root)
    for key in ("source_text", "source_content", "source_excerpt"):
        inline = record.get(key)
        if isinstance(inline, str) and inline.strip():
            return (
                inline,
                str(resolved_path) if resolved_path else None,
                None if source_error == "missing_reference" else source_error,
            )
    if resolved_path is not None:
        try:
            raw = resolved_path.read_bytes()
            return (
                raw.decode("utf-8"),
                str(resolved_path),
                None,
            )
        except UnicodeDecodeError:
            return "", str(resolved_path), "invalid_utf8"
        except OSError:
            return "", str(resolved_path), "missing_file"
    return "", str(record.get("source_path") or record.get("source") or ""), source_error


def _fidelity_review(
    record: dict[str, Any],
    source_root: Path | None,
    min_overlap: float,
    min_output_support: float = DEFAULT_MIN_OUTPUT_SUPPORT,
) -> list[str]:
    flags: list[str] = []
    source, resolved_path, source_error = _source_text(record, source_root)
    if source_error == "missing_reference":
        flags.append("review_missing_source")
        return flags
    if source_error == "missing_file":
        flags.append("review_missing_source")
        return flags
    if source_error == "invalid_utf8":
        flags.append("review_source_encoding")
        return flags
    schema = _schema_name(record)
    input_text = _record_input(record, schema)
    output_text = _record_output(record, schema)
    unit_terms = _tokens(f"{input_text} {output_text}")
    source_terms = _tokens(source)
    if source_terms and unit_terms:
        overlap = len(unit_terms & source_terms) / len(unit_terms)
        if overlap < min_overlap:
            flags.append("review_source_overlap")
    if output_text and source and not (_tokens(output_text) & source_terms):
        flags.append("review_unsubstantiated")
    evidence_record = dict(record)
    evidence_record["output"] = output_text
    grounding_flags, _evidence = output_grounding_flags(
        evidence_record,
        min_support=min_output_support,
        source_text=source,
    )
    flags.extend(grounding_flags)
    expected_hash = record.get("source_sha256")
    if expected_hash and (
        not isinstance(expected_hash, str) or not SHA256_RE.fullmatch(expected_hash.strip())
    ):
        flags.append("review_source_hash_format")
    if expected_hash and resolved_path:
        try:
            actual_hash = hashlib.sha256(Path(resolved_path).read_bytes()).hexdigest()
            if actual_hash.casefold() != str(expected_hash).casefold():
                flags.append("review_source_hash")
        except OSError:
            pass
    excerpt_hash = record.get("source_excerpt_sha256")
    excerpt = record.get("source_excerpt")
    if excerpt_hash and isinstance(excerpt, str):
        excerpt_digest = hashlib.sha256(excerpt.strip().encode("utf-8")).hexdigest()
        if not SHA256_RE.fullmatch(str(excerpt_hash).strip()) or excerpt_digest.casefold() != str(excerpt_hash).casefold():
            flags.append("review_source_excerpt_hash")
    source_file = record.get("source_file")
    source_path = record.get("source_path")
    if isinstance(source_file, str) and isinstance(source_path, str) and source_file and source_path:
        if Path(source_path).name != source_file:
            flags.append("review_source_file_path")
    locator = record.get("source_locator")
    if isinstance(locator, dict):
        if "char_start" in locator or "char_end" in locator:
            try:
                start = int(locator.get("char_start"))
                end = int(locator.get("char_end"))
                if start < 0 or end <= start:
                    flags.append("review_source_locator")
            except (TypeError, ValueError):
                flags.append("review_source_locator")
    elif "char_start" in record or "char_end" in record:
        try:
            start = int(record.get("char_start"))
            end = int(record.get("char_end"))
            if start < 0 or end <= start:
                flags.append("review_source_locator")
        except (TypeError, ValueError):
            flags.append("review_source_locator")
    return list(dict.fromkeys(flags))


def validate(
    path: Path,
    *,
    source_root: Path | None = None,
    min_source_overlap: float = 0.08,
    min_output_support: float = DEFAULT_MIN_OUTPUT_SUPPORT,
) -> dict[str, Any]:
    counts = Counter()
    ids: Counter[str] = Counter()
    groups: dict[tuple[str, str], list[int]] = defaultdict(list)
    group_totals: dict[tuple[str, str], int] = {}
    group_total_values: dict[tuple[str, str], set[int]] = defaultdict(set)
    parent_metadata_errors: list[dict[str, Any]] = []
    lengths: list[int] = []
    errors: list[dict[str, Any]] = []
    fidelity_reviews: list[dict[str, Any]] = []
    schema_counts: Counter[str] = Counter()

    with path.open("rb") as handle:
        for line_number, raw_bytes in enumerate(handle, start=1):
            try:
                raw = raw_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                counts["invalid_utf8"] += 1
                errors.append({"line": line_number, "kind": "invalid_utf8", "detail": str(exc)})
                continue
            if not raw.strip():
                counts["blank_lines"] += 1
                continue
            counts["records"] += 1
            try:
                record = json.loads(raw)
            except json.JSONDecodeError as exc:
                counts["invalid_json"] += 1
                errors.append({"line": line_number, "kind": "invalid_json", "detail": str(exc)})
                continue
            if not isinstance(record, dict):
                counts["invalid_record"] += 1
                errors.append({"line": line_number, "kind": "record_not_object"})
                continue

            identity = record.get("unit_id") or record.get("id")
            if identity:
                ids[str(identity)] += 1
            schema = _schema_name(record)
            schema_counts[schema] += 1
            required_fields = _required_fields(record, schema)
            missing = [
                field
                for field in required_fields
                if not isinstance(record.get(field), str) or not record[field].strip()
            ]
            if schema == "unknown":
                missing = ["text or instruction/input/output or structured fields"]
            if missing:
                counts["missing_required_fields"] += 1
                errors.append({"line": line_number, "kind": "missing_required_fields", "fields": missing})
            input_text = _record_input(record, schema)
            output_text = _record_output(record, schema)
            lengths.append(len(input_text))
            generated_boundaries = (
                record.get("input_boundary_safe") is True
                and record.get("output_boundary_safe") is True
                and record.get("output_truncated") is False
            )
            if (
                (TRAILING_MARKER_RE.search(input_text) or TRAILING_MARKER_RE.search(output_text))
                and not generated_boundaries
            ):
                counts["trailing_cut_markers"] += 1
            if record.get("output_truncated") is True:
                counts["declared_output_truncation"] += 1
            if schema == "instruction_input_output" and record.get("input_boundary_safe") is not True:
                counts["missing_input_boundary_metadata"] += 1
            parent_keys = (
                "source_chunk_index",
                "source_chunk_total",
                "source_chunk_char_start",
                "source_chunk_char_end",
                "source_chunk_locator",
                "source_chunk_citation",
                "source_chunk_excerpt_sha256",
            )
            if any(key in record for key in parent_keys):
                parent_error: dict[str, Any] | None = None
                parent_index = record.get("source_chunk_index")
                parent_total = record.get("source_chunk_total")
                if parent_index is not None or parent_total is not None:
                    try:
                        index_value = int(parent_index)
                        total_value = int(parent_total)
                        if index_value < 1 or total_value < 1 or index_value > total_value:
                            raise ValueError
                    except (TypeError, ValueError):
                        parent_error = {
                            "line": line_number,
                            "kind": "invalid_source_chunk_metadata",
                            "fields": ["source_chunk_index", "source_chunk_total"],
                        }
                start = record.get("source_chunk_char_start")
                end = record.get("source_chunk_char_end")
                if parent_error is None and (start is not None or end is not None):
                    try:
                        if start is None or end is None or int(start) < 0 or int(end) <= int(start):
                            raise ValueError
                    except (TypeError, ValueError):
                        parent_error = {
                            "line": line_number,
                            "kind": "invalid_source_chunk_locator",
                            "fields": ["source_chunk_char_start", "source_chunk_char_end"],
                        }
                parent_locator = record.get("source_chunk_locator")
                if parent_error is None and parent_locator is not None:
                    if not isinstance(parent_locator, dict):
                        parent_error = {
                            "line": line_number,
                            "kind": "invalid_source_chunk_locator",
                            "fields": ["source_chunk_locator"],
                        }
                    else:
                        locator_start = parent_locator.get("char_start")
                        locator_end = parent_locator.get("char_end")
                        if locator_start is not None or locator_end is not None:
                            try:
                                if (
                                    locator_start is None
                                    or locator_end is None
                                    or int(locator_start) < 0
                                    or int(locator_end) <= int(locator_start)
                                ):
                                    raise ValueError
                            except (TypeError, ValueError):
                                parent_error = {
                                    "line": line_number,
                                    "kind": "invalid_source_chunk_locator",
                                    "fields": ["source_chunk_locator"],
                                }
                parent_hash = record.get("source_chunk_excerpt_sha256")
                if parent_error is None and parent_hash and not SHA256_RE.fullmatch(str(parent_hash).strip()):
                    parent_error = {
                        "line": line_number,
                        "kind": "invalid_source_chunk_excerpt_hash",
                        "fields": ["source_chunk_excerpt_sha256"],
                    }
                if parent_error is not None:
                    counts[parent_error["kind"]] += 1
                    parent_metadata_errors.append(parent_error)
            if record.get("chunk_index") is not None or record.get("chunk_total") is not None:
                try:
                    chunk_index = int(record.get("chunk_index"))
                    chunk_total = int(record.get("chunk_total"))
                    if chunk_index < 1 or chunk_total < 1 or chunk_index > chunk_total:
                        raise ValueError
                except (TypeError, ValueError):
                    counts["invalid_chunk_metadata"] += 1
                else:
                    source_key = (
                        record.get("source_id")
                        or record.get("source_path")
                        or record.get("source")
                        or ""
                    )
                    group = (str(source_key), str(record.get("section", "")))
                    groups[group].append(chunk_index)
                    group_totals[group] = max(group_totals.get(group, 0), chunk_total)
                    group_total_values[group].add(chunk_total)
            fidelity_flags = _fidelity_review(
                record,
                source_root,
                min_source_overlap,
                min_output_support,
            )
            if fidelity_flags:
                for flag in fidelity_flags:
                    counts[flag] += 1
                fidelity_reviews.append(
                    {
                        "line": line_number,
                        "id": record.get("unit_id") or record.get("id"),
                        "flags": fidelity_flags,
                    }
                )

    duplicate_ids = sorted(key for key, count in ids.items() if count > 1)
    incomplete_groups = []
    inconsistent_groups = []
    duplicate_chunk_groups = []
    for (source, section), indices in groups.items():
        expected = set(range(1, group_totals.get((source, section), max(indices)) + 1))
        missing = sorted(expected - set(indices))
        if missing:
            incomplete_groups.append({"source": source, "section": section, "missing_indices": missing})
        if len(group_total_values.get((source, section), set())) > 1:
            inconsistent_groups.append(
                {
                    "source": source,
                    "section": section,
                    "declared_totals": sorted(group_total_values[(source, section)]),
                }
            )
        duplicate_indices = sorted(
            index for index, count in Counter(indices).items() if count > 1
        )
        if duplicate_indices:
            duplicate_chunk_groups.append(
                {
                    "source": source,
                    "section": section,
                    "duplicate_indices": duplicate_indices,
                }
            )

    counts["duplicate_ids"] = len(duplicate_ids)
    counts["incomplete_chunk_groups"] = len(incomplete_groups)
    counts["inconsistent_chunk_groups"] = len(inconsistent_groups)
    counts["duplicate_chunk_groups"] = len(duplicate_chunk_groups)
    review_flags = {
        "trailing_cut_markers",
        "missing_required_fields",
        "invalid_json",
        "invalid_record",
        "missing_input_boundary_metadata",
        "review_missing_source",
        "review_source_overlap",
        "review_unsubstantiated",
        "review_output_grounding",
        "review_source_hash",
        "review_source_hash_format",
        "review_source_excerpt_hash",
        "review_source_file_path",
        "review_source_locator",
        "invalid_chunk_metadata",
        "invalid_source_chunk_metadata",
        "invalid_source_chunk_locator",
        "invalid_source_chunk_excerpt_hash",
        "review_source_encoding",
        "invalid_utf8",
    }
    needs_review = bool(
        errors
        or duplicate_ids
        or incomplete_groups
        or inconsistent_groups
        or duplicate_chunk_groups
        or parent_metadata_errors
        or any(counts[key] for key in review_flags)
    )
    report = {
        "input": str(path),
        "counts": dict(counts),
        "schema_counts": dict(schema_counts),
        "input_length": {
            "min": min(lengths) if lengths else 0,
            "max": max(lengths) if lengths else 0,
            "average": round(sum(lengths) / len(lengths), 2) if lengths else 0,
        },
        "duplicate_ids": duplicate_ids[:100],
        "incomplete_chunk_groups": incomplete_groups[:100],
        "inconsistent_chunk_groups": inconsistent_groups[:100],
        "duplicate_chunk_groups": duplicate_chunk_groups[:100],
        "errors": errors[:100],
        "source_fidelity_reviews": fidelity_reviews[:100],
        "parent_metadata_errors": parent_metadata_errors[:100],
        "semantic_validation": {
            "performed": False,
            "lexical_evidence_check": True,
            "min_output_support": min_output_support,
            "interpretation": (
                "Output/source token overlap routes weakly supported units to review; "
                "it does not establish semantic entailment or factual correctness."
            ),
        },
        "status": "review" if needs_review else "ok",
    }
    return report


def main() -> None:
    args = parse_args()
    report = validate(
        Path(args.input),
        source_root=Path(args.source_root) if args.source_root else None,
        min_source_overlap=args.min_source_overlap,
        min_output_support=args.min_output_support,
    )
    output = Path(args.report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "counts": report["counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
