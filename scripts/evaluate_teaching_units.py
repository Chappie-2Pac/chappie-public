#!/usr/bin/env python3
"""Evaluate teaching units against an explicit, offline gold specification.

The evaluator checks curated assertions and verbatim quotes supplied by a
human gold-set author. It is intentionally deterministic: lexical matching is
used for reproducible regression checks, while the report clearly separates
those checks from human review and from genuine open-ended semantic judging.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = 1
TOKEN_RE = re.compile(r"\s+", re.UNICODE)
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
MANUAL_REVIEW_RUBRIC = (
    "source_faithfulness",
    "specificity",
    "completeness",
    "no_invented_claims",
    "duplicate_free",
)
PROVENANCE_FIELDS = (
    "unit_id",
    "source_id",
    "source_file",
    "source_path",
    "source_sha256",
    "extraction_method",
    "citation",
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Teaching-unit JSONL")
    parser.add_argument("--gold", required=True, help="Gold specification JSON")
    parser.add_argument("--report", required=True, help="Evaluation report JSON")
    parser.add_argument(
        "--manual-review",
        help="Optional JSON map of sampled unit_id -> {decision, notes}",
    )
    return parser.parse_args(argv)


def _normalize(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return TOKEN_RE.sub(" ", value.replace("\u00a0", " ")).strip().casefold()


def _iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                value = json.loads(raw)
            except json.JSONDecodeError as exc:
                yield {"_line": line_number, "_parse_error": str(exc)}
                continue
            if isinstance(value, dict):
                value.setdefault("_line", line_number)
                yield value


def _answer_text(unit: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("output", "core_idea", "why_it_matters", "key_points", "facts", "text"):
        value = unit.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value if isinstance(item, (str, int, float)))
    return "\n".join(part for part in parts if part).strip()


def _source_values(unit: dict[str, Any]) -> set[str]:
    values: set[str] = set()
    for key in ("source", "source_path", "source_file"):
        value = unit.get(key)
        if isinstance(value, dict):
            value = value.get("path") or value.get("file")
        if isinstance(value, str) and value.strip():
            raw = value.strip()
            values.add(_normalize(raw))
            values.add(_normalize(Path(raw).name))
    return values


def _document_source_values(document: dict[str, Any]) -> set[str]:
    values: set[str] = set()
    expected = document.get("source")
    if isinstance(expected, dict):
        expected_values = [expected.get("path"), expected.get("file")]
    else:
        expected_values = [expected]
    expected_values.extend([document.get("source_path"), document.get("source_file")])
    for value in expected_values:
        if isinstance(value, str) and value.strip():
            raw = value.strip()
            values.add(_normalize(raw))
            values.add(_normalize(Path(raw).name))
    return values


def _source_matches(unit: dict[str, Any], document: dict[str, Any]) -> bool:
    expected_source_id = document.get("source_id")
    if expected_source_id is not None and str(unit.get("source_id") or "") != str(expected_source_id):
        return False
    expected_hash = document.get("source_sha256")
    if expected_hash is not None and str(unit.get("source_sha256") or "").casefold() != str(expected_hash).casefold():
        return False
    wanted_values = _document_source_values(document)
    if not wanted_values:
        return False
    return bool(_source_values(unit) & wanted_values)


def _document_match_score(unit: dict[str, Any], document: dict[str, Any]) -> int:
    """Score explicit identity fields so duplicate basenames stay ambiguous."""

    score = 0
    if document.get("source_id") is not None and str(unit.get("source_id") or "") == str(document["source_id"]):
        score += 100
    if document.get("source_sha256") is not None and str(unit.get("source_sha256") or "").casefold() == str(document["source_sha256"]).casefold():
        score += 90
    unit_path = _normalize(unit.get("source_path"))
    unit_source_value = unit.get("source")
    if isinstance(unit_source_value, dict):
        unit_source_value = unit_source_value.get("path") or unit_source_value.get("file")
    unit_source = _normalize(unit_source_value)
    expected_path = _normalize(document.get("source_path"))
    expected_file = _normalize(document.get("source_file"))
    expected_source = document.get("source")
    if isinstance(expected_source, dict):
        expected_source_path = _normalize(expected_source.get("path"))
        expected_source_file = _normalize(expected_source.get("file"))
    else:
        expected_source_path = _normalize(expected_source)
        expected_source_file = _normalize(Path(str(expected_source)).name) if expected_source else ""
    if expected_path and unit_path == expected_path:
        score += 80
    if expected_file and _normalize(unit.get("source_file")) == expected_file:
        score += 40
    if expected_source_path and (unit_path == expected_source_path or unit_source == expected_source_path):
        score += 30
    if expected_source_file and _normalize(Path(str(unit.get("source_file") or "")).name) == expected_source_file:
        score += 10
    return score


def _resolve_document_match(
    unit: dict[str, Any], candidates: list[tuple[int, dict[str, Any]]]
) -> int | None:
    if len(candidates) == 1:
        return candidates[0][0]
    scored = [(index, _document_match_score(unit, document)) for index, document in candidates]
    best_score = max(score for _index, score in scored)
    best = [index for index, score in scored if score == best_score]
    return best[0] if best_score > 0 and len(best) == 1 else None


def _as_phrases(item: object) -> list[str]:
    if isinstance(item, str):
        return [item] if item.strip() else []
    if isinstance(item, list):
        return [value for value in item if isinstance(value, str) and value.strip()]
    return []


def _match_assertion(assertion: dict[str, Any], answer: str) -> bool:
    phrases = [_normalize(value) for value in _as_phrases(assertion.get("phrases"))]
    phrases = [value for value in phrases if value]
    if not phrases:
        return False
    mode = str(assertion.get("mode") or "any").strip().lower()
    if mode == "all":
        return all(value in answer for value in phrases)
    return any(value in answer for value in phrases)


def _match_quote(item: object, answer: str) -> bool:
    phrases = [_normalize(value) for value in _as_phrases(item)]
    phrases = [value for value in phrases if value]
    return any(value in answer for value in phrases)


def _chunk_coverage(units: list[dict[str, Any]]) -> float | None:
    totals: list[int] = []
    indices: set[int] = set()
    for unit in units:
        try:
            index = int(unit.get("chunk_index"))
            total = int(unit.get("chunk_total"))
        except (TypeError, ValueError):
            continue
        if index > 0 and total > 0:
            indices.add(index)
            totals.append(total)
    if not totals:
        return None
    total = max(totals)
    return len(indices & set(range(1, total + 1))) / total


def _duplicate_ratio(units: list[dict[str, Any]]) -> float:
    values = [_normalize(_answer_text(unit)) for unit in units if _answer_text(unit)]
    if not values:
        return 0.0
    return (len(values) - len(set(values))) / len(values)


def _provenance_complete(unit: dict[str, Any]) -> bool:
    return all(isinstance(unit.get(field), str) and unit[field].strip() for field in PROVENANCE_FIELDS)


def _provenance_issues(unit: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    if not _provenance_complete(unit):
        issues.append("missing_required_provenance")
    source_hash = unit.get("source_sha256")
    if source_hash and (not isinstance(source_hash, str) or not SHA256_RE.fullmatch(source_hash.strip())):
        issues.append("invalid_source_sha256")
    source_path = unit.get("source_path")
    source_file = unit.get("source_file")
    if isinstance(source_path, str) and isinstance(source_file, str) and source_path and source_file:
        if Path(source_path).name != source_file:
            issues.append("source_file_path_mismatch")
    if source_hash and isinstance(source_hash, str) and SHA256_RE.fullmatch(source_hash.strip()) and isinstance(source_path, str):
        local_path = Path(source_path)
        if local_path.is_file():
            actual_hash = hashlib.sha256(local_path.read_bytes()).hexdigest()
            if actual_hash.casefold() != source_hash.casefold():
                issues.append("source_hash_mismatch")
    excerpt_hash = unit.get("source_excerpt_sha256")
    excerpt = unit.get("source_excerpt") or unit.get("input")
    if excerpt_hash and isinstance(excerpt, str):
        excerpt_digest = hashlib.sha256(excerpt.strip().encode("utf-8")).hexdigest()
        if not SHA256_RE.fullmatch(str(excerpt_hash).strip()):
            issues.append("invalid_source_excerpt_sha256")
        elif excerpt_digest.casefold() != str(excerpt_hash).casefold():
            issues.append("source_excerpt_hash_mismatch")
    locator = unit.get("source_locator")
    if isinstance(locator, dict) and ("char_start" in locator or "char_end" in locator):
        try:
            start = int(locator.get("char_start"))
            end = int(locator.get("char_end"))
            if start < 0 or end <= start:
                issues.append("invalid_source_locator")
        except (TypeError, ValueError):
            issues.append("invalid_source_locator")
    return list(dict.fromkeys(issues))


def _sample_units(units: list[dict[str, Any]], size: int) -> list[dict[str, Any]]:
    """Choose a deterministic, stratified sample instead of the first rows.

    A lexicographically first sample is easy to reproduce but can hide whole
    classes of failures when the input is grouped by source or status.  The
    round-robin below first spreads the sample over quality/status strata and
    then over source files; remaining slots are filled in stable order.
    """

    limit = max(0, size)
    if not limit:
        return []

    def stable_id(item: dict[str, Any]) -> str:
        return str(item.get("unit_id") or item.get("id") or item.get("_line"))

    def source_name(item: dict[str, Any]) -> str:
        source = item.get("source_file") or item.get("source_path") or item.get("source")
        if isinstance(source, dict):
            source = source.get("file") or source.get("path") or "unknown"
        return str(source or "unknown")

    def status_name(item: dict[str, Any]) -> str:
        flags = item.get("quality_flags")
        if isinstance(flags, list) and flags:
            return str(flags[0])
        return str(item.get("quality_status") or item.get("decision") or "unclassified")

    ordered = sorted(units, key=lambda item: (status_name(item), source_name(item), stable_id(item)))
    selected: list[dict[str, Any]] = []
    used_statuses: set[str] = set()
    used_sources: set[str] = set()
    remaining = list(ordered)
    # Prefer a new quality/status class and a new source file.  This keeps a
    # small sample useful even when the input is grouped by source.
    while remaining and len(selected) < limit:
        ranked = sorted(
            remaining,
            key=lambda item: (
                -(
                    int(status_name(item) not in used_statuses) * 2
                    + int(source_name(item) not in used_sources)
                ),
                status_name(item),
                source_name(item),
                stable_id(item),
            ),
        )
        chosen = ranked[0]
        selected.append(chosen)
        remaining.remove(chosen)
        used_statuses.add(status_name(chosen))
        used_sources.add(source_name(chosen))

    sample: list[dict[str, Any]] = []
    for unit in selected:
        source = source_name(unit)
        sample.append(
            {
                "unit_id": unit.get("unit_id") or unit.get("id") or f"line:{unit.get('_line')}",
                "source": source,
                "citation": unit.get("citation"),
                "input": unit.get("input") or unit.get("source_excerpt") or unit.get("text") or "",
                "output": _answer_text(unit),
                "sample_stratum": status_name(unit),
                "quality_status": unit.get("quality_status"),
                "quality_flags": unit.get("quality_flags") or [],
                "review_rubric": list(MANUAL_REVIEW_RUBRIC),
                "review_status": "pending_human_review",
            }
        )
    return sample


def _float_threshold(thresholds: dict[str, Any], name: str, default: float) -> float:
    try:
        return float(thresholds.get(name, default))
    except (TypeError, ValueError):
        return default


def evaluate(units: list[dict[str, Any]], gold: dict[str, Any], *, manual_review: dict[str, Any] | None = None) -> dict[str, Any]:
    if gold.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ValueError(f"Unsupported gold schema version: {gold.get('schema_version')}")
    documents = gold.get("documents")
    if not isinstance(documents, list) or not documents:
        raise ValueError("Gold specification must contain a non-empty documents list.")

    thresholds = gold.get("thresholds") if isinstance(gold.get("thresholds"), dict) else {}
    min_statement_recall = _float_threshold(thresholds, "min_statement_recall", 1.0)
    min_quote_recall = _float_threshold(thresholds, "min_quote_recall", 1.0)
    min_source_coverage = _float_threshold(thresholds, "min_source_coverage", 1.0)
    max_duplicate_ratio = _float_threshold(thresholds, "max_duplicate_ratio", 0.0)
    max_forbidden_matches = int(thresholds.get("max_forbidden_matches", 0) or 0)
    require_provenance = bool(thresholds.get("require_provenance", True))
    required_review_dimensions = tuple(
        str(value).strip()
        for value in (gold.get("manual_review_dimensions") or [])
        if str(value).strip() in MANUAL_REVIEW_RUBRIC
    )

    parse_errors = [unit for unit in units if unit.get("_parse_error")]
    valid_units = [unit for unit in units if not unit.get("_parse_error")]
    by_document: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unlisted: list[dict[str, Any]] = []
    ambiguous_matches: list[dict[str, Any]] = []
    for unit in valid_units:
        candidates = [
            (index, document)
            for index, document in enumerate(documents)
            if isinstance(document, dict) and _source_matches(unit, document)
        ]
        match_index = _resolve_document_match(unit, candidates)
        if match_index is not None:
            by_document[str(match_index)].append(unit)
        else:
            unlisted.append(unit)
            if candidates:
                ambiguous_matches.append(
                    {
                        "unit_id": unit.get("unit_id") or unit.get("id") or unit.get("_line"),
                        "candidate_documents": [index for index, _document in candidates],
                    }
                )

    document_reports: list[dict[str, Any]] = []
    statement_hits = statement_total = quote_hits = quote_total = 0
    forbidden_matches = 0
    provenance_complete = 0
    provenance_issue_counts: Counter[str] = Counter()
    coverage_values: list[float] = []
    duplicate_units = 0

    for index, raw_document in enumerate(documents):
        if not isinstance(raw_document, dict):
            raise ValueError(f"Gold document {index} is not an object.")
        doc_units = by_document.get(str(index), [])
        answer = "\n".join(_answer_text(unit) for unit in doc_units)
        normalized_answer = _normalize(answer)
        assertions = raw_document.get("required_statements") or []
        quotes = raw_document.get("required_quotes") or []
        forbidden = _as_phrases(raw_document.get("forbidden_phrases"))
        statement_results = []
        for assertion in assertions:
            if not isinstance(assertion, dict):
                continue
            matched = _match_assertion(assertion, normalized_answer)
            statement_total += 1
            statement_hits += int(matched)
            statement_results.append({"id": assertion.get("id"), "matched": matched})
        quote_results = []
        for quote in quotes:
            matched = _match_quote(quote, normalized_answer)
            quote_total += 1
            quote_hits += int(matched)
            quote_results.append({"quote": quote, "matched": matched})
        forbidden_results = [
            phrase for phrase in forbidden if _normalize(phrase) and _normalize(phrase) in normalized_answer
        ]
        forbidden_matches += len(forbidden_results)
        provenance_issues_by_line = {
            str(unit.get("_line")): _provenance_issues(unit)
            for unit in doc_units
            if _provenance_issues(unit)
        }
        for issues in provenance_issues_by_line.values():
            provenance_issue_counts.update(issues)
        provenance_missing = list(provenance_issues_by_line)
        provenance_complete += len(doc_units) - len(provenance_missing)
        coverage = _chunk_coverage(doc_units)
        if coverage is not None:
            coverage_values.append(coverage)
        duplicates = int(round(_duplicate_ratio(doc_units) * len(doc_units)))
        duplicate_units += duplicates
        try:
            min_units = int(raw_document.get("min_units", 1) or 0)
        except (TypeError, ValueError):
            min_units = 1
        min_chunk_coverage = _float_threshold(raw_document, "min_chunk_coverage", min_source_coverage)
        document_reports.append(
            {
                "source": raw_document.get("source"),
                "units": len(doc_units),
                "min_units": min_units,
                "statement_recall": (sum(item["matched"] for item in statement_results) / len(statement_results)) if statement_results else 1.0,
                "quote_recall": (sum(item["matched"] for item in quote_results) / len(quote_results)) if quote_results else 1.0,
                "required_statements": statement_results,
                "required_quotes": quote_results,
                "forbidden_matches": forbidden_results,
                "chunk_coverage": coverage,
                "min_chunk_coverage": min_chunk_coverage,
                "duplicate_ratio": _duplicate_ratio(doc_units),
                "provenance_missing_lines": provenance_missing,
                "provenance_issues": provenance_issues_by_line,
                "pass": (
                    len(doc_units) >= min_units
                    and all(item["matched"] for item in statement_results)
                    and all(item["matched"] for item in quote_results)
                    and not forbidden_results
                    and _duplicate_ratio(doc_units) <= max_duplicate_ratio
                    and (coverage is not None and coverage >= min_chunk_coverage if min_chunk_coverage > 0 else True)
                    and (not require_provenance or not provenance_missing)
                ),
            }
        )

    statement_recall = statement_hits / statement_total if statement_total else 1.0
    quote_recall = quote_hits / quote_total if quote_total else 1.0
    source_coverage = min(coverage_values) if coverage_values else 0.0
    total_provenance = len(valid_units)
    provenance_ratio = provenance_complete / total_provenance if total_provenance else 0.0
    sample_size = int(gold.get("manual_sample_size", 3) or 0)
    sample = _sample_units(valid_units, sample_size)
    reviewed = 0
    rejected = 0
    dimension_failures = 0
    if isinstance(manual_review, dict):
        for item in sample:
            decision = manual_review.get(str(item["unit_id"]))
            if isinstance(decision, dict) and str(decision.get("decision") or "").lower() in {"accept", "reject"}:
                normalized_decision = str(decision["decision"]).lower()
                dimensions = decision.get("dimensions")
                dimension_values = {
                    name: str(dimensions.get(name) or "").strip().lower()
                    for name in MANUAL_REVIEW_RUBRIC
                } if isinstance(dimensions, dict) else {}
                missing_dimensions = [
                    name
                    for name in required_review_dimensions
                    if dimension_values.get(name) not in {"pass", "passed", "ok", "fail", "failed", "reject", "rejected"}
                ]
                failed_dimensions = [
                    name
                    for name in required_review_dimensions
                    if dimension_values.get(name) in {"fail", "failed", "reject", "rejected"}
                ]
                if missing_dimensions:
                    item["review_status"] = "pending_dimensions"
                elif failed_dimensions:
                    item["review_status"] = "reject"
                    dimension_failures += 1
                    rejected += 1
                else:
                    item["review_status"] = normalized_decision
                item["review_notes"] = str(decision.get("notes") or "")
                item["review_dimensions"] = dimensions if isinstance(dimensions, dict) else {}
                item["review_missing_dimensions"] = missing_dimensions
                if not missing_dimensions:
                    reviewed += 1
                    rejected += int(normalized_decision == "reject")

    automated_pass = (
        not parse_errors
        and all(report["pass"] for report in document_reports)
        and statement_recall >= min_statement_recall
        and quote_recall >= min_quote_recall
        and source_coverage >= min_source_coverage
        and forbidden_matches <= max_forbidden_matches
        and (not require_provenance or provenance_ratio == 1.0)
        and (duplicate_units / len(valid_units) if valid_units else 0.0) <= max_duplicate_ratio
    )
    manual_pending = bool(sample) and reviewed < len(sample)
    manual_rejected = rejected > 0
    status = "fail" if (not automated_pass or manual_rejected) else (
        "manual_review_pending" if manual_pending else "pass"
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "automated_pass": automated_pass,
        "manual_review_pending": manual_pending,
        "input_records": len(units),
        "parse_errors": [{"line": unit.get("_line"), "error": unit.get("_parse_error")} for unit in parse_errors],
        "unlisted_units": len(unlisted),
        "ambiguous_source_matches": ambiguous_matches[:100],
        "metrics": {
            "statement_recall": round(statement_recall, 6),
            "quote_recall": round(quote_recall, 6),
            "min_source_coverage": round(source_coverage, 6),
            "forbidden_matches": forbidden_matches,
            "duplicate_ratio": round(duplicate_units / len(valid_units), 6) if valid_units else 0.0,
            "provenance_complete_ratio": round(provenance_ratio, 6),
            "provenance_issue_counts": dict(sorted(provenance_issue_counts.items())),
        },
        "thresholds": {
            "min_statement_recall": min_statement_recall,
            "min_quote_recall": min_quote_recall,
            "min_source_coverage": min_source_coverage,
            "max_forbidden_matches": max_forbidden_matches,
            "max_duplicate_ratio": max_duplicate_ratio,
            "require_provenance": require_provenance,
        },
        "documents": document_reports,
        "manual_sample": sample,
        "manual_sample_reviewed": reviewed,
        "manual_sample_rejected": rejected,
        "manual_review_dimension_failures": dimension_failures,
        "manual_review_dimensions_required": list(required_review_dimensions),
        "manual_review_pass": bool(sample) and reviewed == len(sample) and rejected == 0
        if sample
        else True,
        "interpretation": (
            "Gold assertions and quotes are deterministic regression checks. "
            "They do not prove open-ended semantic entailment; the listed sample "
            "requires human review before release. The optional rubric covers "
            "source faithfulness, specificity, completeness, invented claims, "
            "and duplicates."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    units_path = Path(args.input).expanduser()
    gold_path = Path(args.gold).expanduser()
    report_path = Path(args.report).expanduser()
    units = list(_iter_jsonl(units_path))
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    if not isinstance(gold, dict):
        raise SystemExit("Gold specification must be a JSON object.")
    manual_review = None
    if args.manual_review:
        payload = json.loads(Path(args.manual_review).expanduser().read_text(encoding="utf-8"))
        manual_review = payload if isinstance(payload, dict) else None
    report = evaluate(units, gold, manual_review=manual_review)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "metrics": report["metrics"]}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
