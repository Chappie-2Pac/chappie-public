#!/usr/bin/env python3
"""
export_training_ready_units.py

Exportiert trainingsreife Teaching Units im Hybrid-Format (Meta + Text)
für lokales LLM-Training (z.B. Mistral 7B Instruct).

Filterlogik:
A) decision = 'keep'
B) decision = 'revise' AND quality >= 0.6 AND engineering_value >= 0.5
   AND NOT intro/outro/meta
C) curated units without an explicit review remain review-only unless the
   caller explicitly proves that the source folder was operator-curated

Maximale Segmentlänge: 2048 Zeichen; lange Einheiten werden ohne Textverlust
an lesbaren Grenzen segmentiert.
"""

import duckdb
import json
import argparse
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
from quality_gate import classify_text, find_near_duplicates  # noqa: E402
from repair_source_chunks import clean_source  # noqa: E402
from teaching_unit_quality import course_meta_flags  # noqa: E402

try:
    from semantic_chunker import semantic_chunks
except ImportError:  # pragma: no cover
    from .semantic_chunker import semantic_chunks

DB_PATH = "data_curator.db"
MAX_CHARS = 2048
STOPWORDS = {"and", "the", "with", "from", "that", "this", "der", "die", "das", "und", "für", "ein", "eine"}


def _terms(text: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[\w][\w'-]{2,}", text)
        if token.lower() not in STOPWORDS
    }


def _normalized_export_text(text: object) -> str:
    """Normalize export text for the exact-duplicate safety gate."""
    if not isinstance(text, str):
        return ""
    return " ".join(text.casefold().split())


def _review_join_sql(con) -> tuple[str, str]:
    """Return a latest-review CTE and its join clause.

    The curator database is append-only for reviews. A plain join would turn
    one teaching unit into one export row per historical review and could keep
    an old ``keep`` decision alive after a newer ``drop``. Prefer the newest
    timestamp and use the review UUID as a deterministic tie breaker. Small
    legacy/test databases may omit those columns; they still get one review
    row per unit instead of an accidental multiplicative join.
    """
    columns = {
        str(row[0])
        for row in con.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'teaching_unit_reviews'
            """
        ).fetchall()
    }
    order_parts = []
    if "created_at" in columns:
        order_parts.append("created_at DESC NULLS LAST")
    if "review_id" in columns:
        order_parts.append("CAST(review_id AS VARCHAR) DESC NULLS LAST")
    if not order_parts:
        order_parts.append("unit_id")
    cte = f"""
        WITH latest_reviews AS (
            SELECT unit_id, decision, quality, engineering_value, notes
            FROM teaching_unit_reviews
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY unit_id
                ORDER BY {', '.join(order_parts)}
            ) = 1
        )
    """
    return cte, "LEFT JOIN latest_reviews r ON u.unit_id = r.unit_id"


def _route_exact_duplicates_to_review(
    buckets: dict[str, list[dict]],
    report: dict,
    output_sources: dict[str, Counter],
) -> None:
    """Move every accepted member of an exact-text group to review.

    Exact duplicates are deliberately fail-closed. Even when two records
    originate from different sources, choosing a winner would discard
    provenance without a human decision. Review-only records participate in
    the grouping so an accepted copy cannot survive beside an already flagged
    copy.
    """
    groups: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for bucket_name in ("accepted", "review"):
        for index, record in enumerate(buckets[bucket_name]):
            normalized = _normalized_export_text(record.get("text"))
            if normalized:
                groups[normalized].append((bucket_name, index))

    duplicate_groups = []
    for normalized, references in groups.items():
        accepted_refs = [ref for ref in references if ref[0] == "accepted"]
        if not accepted_refs or len(references) < 2:
            continue
        ids = [str(buckets[bucket][index].get("id", "")) for bucket, index in references]
        duplicate_groups.append(
            {
                "text_sha1": hashlib.sha1(normalized.encode("utf-8")).hexdigest(),
                "ids": ids,
            }
        )
        for _bucket_name, index in sorted(accepted_refs, key=lambda ref: ref[1], reverse=True):
            record = buckets["accepted"].pop(index)
            record["quality_status"] = "review"
            record["quality_flags"] = list(
                dict.fromkeys(record.get("quality_flags", []) + ["review_duplicate"])
            )
            buckets["review"].append(record)
            source_file = record.get("source_file")
            if source_file:
                output_sources[str(source_file)]["accepted"] -= 1
                output_sources[str(source_file)]["review"] += 1
            report["counts"]["accepted"] -= 1
            report["counts"]["review"] += 1
            report["review_flags"]["review_duplicate"] = (
                report["review_flags"].get("review_duplicate", 0) + 1
            )
    report["exact_duplicate_groups"] = len(duplicate_groups)
    report["exact_duplicate_examples"] = duplicate_groups[:100]


def _cross_language_source(unit_text: str, source_text: str) -> bool:
    """Detect likely translation/transcription mismatch before lexical checks."""
    unit_script, _, _ = classify_text(unit_text)
    source_script, _, _ = classify_text(source_text)
    non_latin_sources = {"arabic", "cyrillic", "greek", "mixed_scripts"}
    return unit_script == "latin" and source_script in non_latin_sources


def _transcription_noise(source_text: str) -> bool:
    """Identify likely ASR text without treating it as missing evidence."""
    lines = [line.strip() for line in source_text.splitlines() if line.strip()]
    if len(lines) < 20:
        return False
    word_counts = [len(re.findall(r"\b\w+\b", line)) for line in lines]
    short_ratio = sum(count <= 3 for count in word_counts) / len(word_counts)
    median_words = sorted(word_counts)[len(word_counts) // 2]
    return short_ratio >= 0.35 or median_words <= 4


def split_readable(text: str, max_chars: int) -> list[str]:
    return [chunk["text"].strip() for chunk in semantic_chunks(text, max_chars) if chunk["text"].strip()]


def _stable_source_id(source_file: object, source_path: object, source_sha256: object) -> str:
    source_key = str(source_sha256 or source_path or source_file or "unknown")
    payload = source_key + "\n" + str(source_file or "unknown")
    return f"src_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


def route_record(
    record: dict,
    *,
    max_chars: int = MAX_CHARS,
    operator_curated: bool = False,
) -> tuple[str, list[str]]:
    """Classify an export record without deleting or rewriting its source."""
    flags: list[str] = []
    text = record.get("text")
    if not isinstance(text, str) or not text.strip():
        return "rejected", ["rejected_empty_or_invalid_text"]
    required_provenance = ("source_path", "source_file", "source_sha256", "extraction_method")
    flags.extend(f"review_missing_{field}" for field in required_provenance if not record.get(field))
    decision = str(record.get("decision") or "").strip().lower()
    if decision in {"drop", "reject", "rejected"}:
        return "rejected", ["rejected_review_decision"]
    if not decision:
        if operator_curated:
            decision = "keep"
        else:
            flags.append("review_missing_decision")
    elif decision not in {"keep", "revise"}:
        flags.append("review_unknown_decision")
    for field, threshold, flag in (
        ("quality", 0.5, "review_low_quality_score"),
        ("engineering_value", 0.5, "review_low_engineering_value"),
    ):
        value = record.get(field)
        if value is not None:
            try:
                if float(value) < threshold:
                    flags.append(flag)
            except (TypeError, ValueError):
                flags.append(f"review_invalid_{field}")
    flags.extend(course_meta_flags(text))
    status = str(record.get("repair_status") or "")
    if status.startswith("review") or status.endswith("_review"):
        flags.append("review_repair_status")
    if len(text) > max_chars:
        flags.append("review_boundary")
    if "\ufffd" in text or any(ord(char) < 32 and char not in "\n\r\t" for char in text):
        flags.append("review_encoding")
    source_path = record.get("source_path")
    if source_path and not Path(str(source_path)).is_file():
        flags.append("review_source_unavailable")
    elif source_path and Path(str(source_path)).is_file():
        source_file_path = Path(str(source_path))
        source_text = source_file_path.read_text(encoding="utf-8", errors="replace")
        if _cross_language_source(text, source_text):
            flags.append("review_cross_language_source")
        elif (
            str(record.get("extraction_method") or "").lower()
            in {"asr", "speech_transcription", "whisper", "transcription"}
            or Path(str(source_path)).suffix.lower() in {".srt", ".vtt"}
        ) and _transcription_noise(source_text):
            flags.append("review_source_transcription_noise")
        else:
            unit_terms = _terms(text)
            source_terms = _terms(source_text)
            overlap = len(unit_terms & source_terms) / len(unit_terms) if unit_terms else 0.0
            if overlap < 0.08:
                flags.append("review_source_overlap")
            if unit_terms and not (unit_terms & source_terms):
                flags.append("review_unsubstantiated")
        expected_hash = record.get("source_sha256")
        if expected_hash:
            actual_hash = hashlib.sha256(source_file_path.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                flags.append("review_source_hash")
    return ("review" if flags else "accepted"), list(dict.fromkeys(flags))


def _source_coverage(
    *,
    source_root: Path | None,
    database_sources: dict[str, int],
    output_sources: dict[str, Counter],
) -> dict[str, object]:
    """Summarize source coverage without claiming semantic completeness.

    The strict SQL selection intentionally omits units without a review
    decision.  Those sources must remain visible in the report instead of
    silently looking like missing input.  A source is therefore considered
    *ingested* when it exists in the local source inventory or in the curator
    database, and *export-reviewed* only when at least one record reached an
    accepted/review/rejected bucket.
    """

    inventory: dict[str, dict[str, object]] = {}
    if source_root and source_root.is_dir():
        for path in sorted(source_root.rglob("*")):
            if not path.is_file():
                continue
            try:
                relative = path.relative_to(source_root).as_posix()
                inventory[path.name] = {
                    "relative_path": relative,
                    "bytes": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            except OSError:
                continue

    known_sources = set(inventory) | set(database_sources)
    source_status: dict[str, str] = {}
    for source in sorted(known_sources):
        buckets = output_sources.get(source, Counter())
        if buckets.get("accepted") and buckets.get("review"):
            status = "accepted_and_review"
        elif buckets.get("accepted"):
            status = "accepted"
        elif buckets.get("review"):
            status = "review"
        elif buckets.get("rejected"):
            status = "rejected_only"
        elif source in database_sources:
            status = "ingested_without_review_decision"
        else:
            status = "inventory_missing_from_database"
        source_status[source] = status

    status_counts = Counter(source_status.values())
    inventory_count = len(inventory)
    ingested_count = sum(1 for source in inventory if source in database_sources)
    export_seen_count = sum(
        1
        for source in known_sources
        if output_sources.get(source)
    )
    export_reviewed_count = sum(
        1
        for source in known_sources
        if output_sources.get(source, Counter()).get("accepted")
        or output_sources.get(source, Counter()).get("review")
        or output_sources.get(source, Counter()).get("rejected")
    )
    return {
        "schema_version": 1,
        "inventory_root": source_root.name if source_root else None,
        "inventory_sources": inventory_count,
        "database_sources": len(database_sources),
        "ingested_sources": ingested_count,
        "ingestion_coverage": round(ingested_count / inventory_count, 6) if inventory_count else None,
        "export_seen_sources": export_seen_count,
        "export_reviewed_sources": export_reviewed_count,
        "export_review_coverage": round(
            export_reviewed_count / inventory_count, 6
        ) if inventory_count else None,
        "fully_processed": not any(
            status == "ingested_without_review_decision" for status in source_status.values()
        ) and not any(status == "inventory_missing_from_database" for status in source_status.values()),
        "status_counts": dict(sorted(status_counts.items())),
        "unreviewed_source_examples": [
            source
            for source, status in source_status.items()
            if status == "ingested_without_review_decision"
        ][:25],
        "missing_from_database_examples": [
            source
            for source, status in source_status.items()
            if status == "inventory_missing_from_database"
        ][:25],
        "source_status": source_status,
        "reason_for_unreviewed": (
            "The curator database contains units for these sources, but the strict "
            "export eligibility query found no explicit keep/revise review decision. "
            "They remain outside the accepted training set until human review or a "
            "new source-backed decision is recorded."
        ),
    }


def repair_export_record(record: dict) -> dict:
    """Remove only source-confirmed formfeed/watermark artifacts in a copy."""
    source_path = record.get("source_path")
    text = record.get("text")
    if not isinstance(source_path, str) or not isinstance(text, str) or not Path(source_path).is_file():
        return record
    raw_source = Path(source_path).read_text(encoding="utf-8", errors="replace")
    _, removed_lines = clean_source(raw_source)
    repaired = text.replace("\f", "\n\n")
    for line in removed_lines:
        repaired = re.sub(rf"(?m)^\s*{re.escape(line)}\s*$\n?", "", repaired)
    repaired = re.sub(r"\n{3,}", "\n\n", repaired).strip()
    if repaired == text:
        return record
    result = dict(record)
    result["text"] = repaired
    result["repair_status"] = "source_artifacts_normalized"
    result["repair_notes"] = {
        "removed_watermark_lines": removed_lines,
        "formfeeds_replaced": text.count("\f"),
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--output-prefix", type=Path, default=Path("training_ready_units"))
    parser.add_argument("--max-chars", type=int, default=MAX_CHARS)
    parser.add_argument(
        "--operator-curated",
        action="store_true",
        help=(
            "Use the operator's prior source-folder selection as the review "
            "basis for units without a DB decision; deterministic export gates "
            "remain fail-closed and this is not semantic human review."
        ),
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        help=(
            "Local source inventory used for coverage reporting "
            "(default: <db-parent>/extracted_outputs)."
        ),
    )
    args = parser.parse_args()
    con = duckdb.connect(str(args.db), read_only=True)
    review_cte, review_join = _review_join_sql(con)

    source_rows = con.execute(
        """
        SELECT f.filename, COUNT(*)
        FROM teaching_units u
        LEFT JOIN files f ON u.source_file = f.file_id
        WHERE f.filename IS NOT NULL
        GROUP BY f.filename
        """
    ).fetchall()
    database_sources = {str(filename): int(count) for filename, count in source_rows}

    rows = con.execute(
        review_cte
        + """
        SELECT
            u.unit_id,
            u.unit_type,
            u.topic,
            u.content,
            r.decision,
            r.quality,
            r.engineering_value,
            r.notes,
            f.path,
            f.filename,
            f.sha256
        FROM teaching_units u
        """
        + review_join
        + """
        LEFT JOIN files f
            ON u.source_file = f.file_id
        WHERE
            (
                r.decision = 'keep'
                OR (
                    r.decision = 'revise'
                    AND r.quality >= 0.6
                    AND r.engineering_value >= 0.5
                    AND (r.notes IS NULL OR r.notes NOT LIKE 'rule:intro%')
                )
                OR u.unit_type = 'curated'
            )
        """
    ).fetchall()

    print(f"[+] Selected {len(rows)} teaching units for export")

    buckets = {"accepted": [], "review": [], "rejected": []}
    report = {
        "schema": 2,
        "input_db": str(args.db),
        "input_db_sha256": hashlib.sha256(args.db.read_bytes()).hexdigest() if args.db.exists() else "",
        "max_chars": args.max_chars,
        "approval_mode": (
            "operator_curated_source_set" if args.operator_curated else "explicit_review"
        ),
        "semantic_review_performed": not args.operator_curated,
        "selected": len(rows),
        "selected_units": len(rows),
        "counts": {"accepted": 0, "review": 0, "rejected": 0},
        "review_flags": {},
        "rejection_reasons": {},
        "original_output_preserved": True,
        "review_selection": {
            "strategy": "latest_created_at_then_review_id",
            "historical_reviews_collapsed": True,
        },
    }
    output_sources: dict[str, Counter] = defaultdict(Counter)

    for (
            unit_id,
            unit_type,
            topic,
            content,
            decision,
            quality,
            engineering_value,
            notes,
            db_source_path,
            db_source_file,
            db_source_sha256,
        ) in rows:

            # content kann JSON-String oder dict sein
            if isinstance(content, str):
                try:
                    content_obj = json.loads(content)
                except json.JSONDecodeError:
                    buckets["rejected"].append({"id": str(unit_id), "quality_flags": ["rejected_invalid_json"]})
                    report["counts"]["rejected"] += 1
                    report["rejection_reasons"]["rejected_invalid_json"] = report["rejection_reasons"].get("rejected_invalid_json", 0) + 1
                    continue
            elif isinstance(content, dict):
                content_obj = content
            else:
                buckets["rejected"].append({"id": str(unit_id), "quality_flags": ["rejected_invalid_content"]})
                report["counts"]["rejected"] += 1
                report["rejection_reasons"]["rejected_invalid_content"] = report["rejection_reasons"].get("rejected_invalid_content", 0) + 1
                continue

            text = content_obj.get("text", "")
            if not isinstance(text, str) or not text.strip():
                buckets["rejected"].append({"id": str(unit_id), "quality_flags": ["rejected_empty_text"]})
                report["counts"]["rejected"] += 1
                report["rejection_reasons"]["rejected_empty_text"] = report["rejection_reasons"].get("rejected_empty_text", 0) + 1
                continue

            text = text.strip()
            chunks = [chunk for chunk in semantic_chunks(text, args.max_chars) if chunk["text"].strip()]
            source_obj = content_obj.get("source") if isinstance(content_obj.get("source"), dict) else {}
            raw_content = content_obj.get("raw")
            raw_source_obj = (
                raw_content.get("source")
                if isinstance(raw_content, dict) and isinstance(raw_content.get("source"), dict)
                else {}
            )
            source_file = (
                content_obj.get("source_file")
                or source_obj.get("file")
                or (raw_content.get("source_file") if isinstance(raw_content, dict) else None)
                or raw_source_obj.get("file")
                or db_source_file
            )
            local_source = None
            if source_file:
                extracted_root = args.db.parent / "extracted_outputs"
                source_name = Path(str(source_file))
                candidates = [
                    extracted_root / source_name.name,
                    extracted_root / f"{source_name.stem}.txt",
                    extracted_root / f"{source_name.stem}.md",
                ]
                local_source = next((candidate for candidate in candidates if candidate.is_file()), None)
            source_path = (
                content_obj.get("source_path")
                or source_obj.get("path")
                or (raw_content.get("source_path") if isinstance(raw_content, dict) else None)
                or raw_source_obj.get("path")
            )
            # The DB may contain an obsolete path from another machine. Use a
            # verified project-local extracted source instead of exposing or
            # reading paths outside the project context.
            if local_source and local_source.is_file():
                source_path = str(local_source.resolve())
                source_file = local_source.name
            elif not source_path or not Path(str(source_path)).is_file():
                source_path = None
            source_sha256 = (
                content_obj.get("source_sha256")
                or (raw_content.get("source_sha256") if isinstance(raw_content, dict) else None)
                or db_source_sha256
            )
            if local_source and local_source.is_file():
                source_sha256 = hashlib.sha256(local_source.read_bytes()).hexdigest()
            if source_path and Path(str(source_path)).is_file() and not source_sha256:
                source_sha256 = hashlib.sha256(Path(str(source_path)).read_bytes()).hexdigest()
            raw_extraction_method = (
                raw_content.get("extraction_method")
                if isinstance(raw_content, dict)
                else None
            )
            extraction_method = (
                content_obj.get("extraction_method")
                or raw_extraction_method
                or "jsonl_import"
            )
            source_id = _stable_source_id(source_file, source_path, source_sha256)
            stable_base_id = (
                content_obj.get("unit_id")
                or (raw_content.get("unit_id") if isinstance(raw_content, dict) else None)
                or str(unit_id)
            )
            for index, chunk in enumerate(chunks, start=1):
                part = chunk["text"].strip()
                record_id = (
                    str(stable_base_id)
                    if len(chunks) == 1
                    else f"{stable_base_id}::segment-{index:03d}"
                )
                record = {
                    "id": record_id,
                    "unit_id": record_id,
                    "source_id": source_id,
                    "provenance_version": 1,
                    "type": unit_type,
                    "topic": topic,
                    "difficulty": content_obj.get("difficulty"),
                    "quality": quality,
                    "engineering_value": engineering_value,
                    "decision": decision,
                    "text": part,
                    "source": {
                        "file": source_file,
                        "path": source_path,
                    },
                    "tags": content_obj.get("tags", []),
                    "source_path": source_path,
                    "source_file": source_file,
                    "source_sha256": source_sha256,
                    "extraction_method": extraction_method,
                    "char_start": chunk["char_start"],
                    "char_end": chunk["char_end"],
                    "chunk_index": index,
                    "chunk_total": len(chunks),
                    "source_locator": {
                        "kind": "source_char_range",
                        "scope": "teaching_unit_text",
                        "char_start": chunk["char_start"],
                        "char_end": chunk["char_end"],
                        "chunk_index": index,
                        "chunk_total": len(chunks),
                    },
                    "citation": (
                        f"{source_file or 'unknown'} :: chars="
                        f"{chunk['char_start']}-{chunk['char_end']}"
                        + (f" sha256={source_sha256}" if source_sha256 else "")
                    ),
                    "source_excerpt_sha256": hashlib.sha256(part.encode("utf-8")).hexdigest(),
                    "repair_status": content_obj.get("repair_status") or "unchanged",
                }
                if len(chunks) > 1:
                    record.update({"segment_of": str(unit_id), "segment_index": index, "segment_count": len(chunks), "repair_status": "segmented_without_loss"})
                if args.operator_curated and not record.get("decision"):
                    record["decision"] = "keep"
                    record["approval_basis"] = "operator_curated_source_set"
                    record["semantic_review_status"] = "not_performed"
                record = repair_export_record(record)
                bucket, flags = route_record(
                    record,
                    max_chars=args.max_chars,
                    operator_curated=args.operator_curated,
                )
                record["quality_status"] = bucket
                record["quality_flags"] = flags
                buckets[bucket].append(record)
                if source_file:
                    output_sources[str(source_file)][bucket] += 1
                report["counts"][bucket] += 1
                target = report["review_flags"] if bucket == "review" else report["rejection_reasons"]
                for flag in flags:
                    target[flag] = target.get(flag, 0) + 1

    # Exact duplicates are review-only before near-duplicate analysis. This
    # catches identical normalized text even when IDs and source files differ.
    _route_exact_duplicates_to_review(buckets, report, output_sources)

    # Near-duplicates are review-only. Move both sides out of accepted so the
    # final accepted file is reproducibly free of known duplicate candidates.
    near_indices, near_pairs = find_near_duplicates(buckets["accepted"], 0.85)
    for index in sorted(near_indices, reverse=True):
        record = buckets["accepted"].pop(index)
        record["quality_status"] = "review"
        record["quality_flags"] = list(dict.fromkeys(record.get("quality_flags", []) + ["review_near_duplicate"]))
        buckets["review"].append(record)
        if record.get("source_file"):
            output_sources[str(record["source_file"])]["accepted"] -= 1
            output_sources[str(record["source_file"])]["review"] += 1
        report["counts"]["accepted"] -= 1
        report["counts"]["review"] += 1
        report["review_flags"]["review_near_duplicate"] = report["review_flags"].get("review_near_duplicate", 0) + 1
    report["near_duplicate_pairs"] = len(near_pairs)
    report["near_duplicate_examples"] = near_pairs[:100]
    report["output_records"] = sum(report["counts"].values())
    source_root = args.source_root or (args.db.parent / "extracted_outputs")
    report["source_coverage"] = _source_coverage(
        source_root=source_root,
        database_sources=database_sources,
        output_sources=output_sources,
    )

    con.close()

    for bucket, records in buckets.items():
        path = args.output_prefix.with_name(f"{args.output_prefix.name}.{bucket}.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    report_path = args.output_prefix.with_name(f"{args.output_prefix.name}.quality-report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"✔ Export completed")
    print(f"Output records: {report['output_records']}")
    print(f"Accepted: {report['counts']['accepted']}")
    print(f"Review: {report['counts']['review']}")
    print(f"Rejected: {report['counts']['rejected']}")
    print(f"Prefix: {args.output_prefix.resolve()}")


if __name__ == "__main__":
    main()
