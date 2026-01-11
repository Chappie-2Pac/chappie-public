#!/usr/bin/env python3
"""
Split teaching_units.jsonl into per-source JSONL files and emit a completeness report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Split teaching units into per-source files.")
    parser.add_argument("--input", required=True, help="Input teaching_units.jsonl path")
    parser.add_argument(
        "--output-dir",
        help="Directory for per-source outputs (default: <input_dir>/teaching_units_by_source)",
    )
    parser.add_argument(
        "--report",
        help="Path for completeness report JSON (default: <input_dir>/teaching_units_completeness.json)",
    )
    parser.add_argument(
        "--scan-index",
        help="Optional scan_index.jsonl to report missing sources",
    )
    return parser.parse_args()


def _safe_output_name(value: str) -> str:
    raw = value or "source"
    stem = Path(raw).stem or raw
    safe = "".join(ch if (ch.isalnum() or ch in {"-", "_"}) else "_" for ch in stem).strip("_")
    if not safe:
        safe = "source"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{safe}_{digest}.jsonl"


def _iter_jsonl(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def _source_key(item: dict) -> str:
    for key in ("source", "source_path", "path", "name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "unknown"


def _scan_index_sources(path: Optional[Path]) -> Set[str]:
    if not path or not path.exists():
        return set()
    sources: Set[str] = set()
    for item in _iter_jsonl(path):
        raw = item.get("path") or item.get("name")
        if isinstance(raw, str) and raw.strip():
            sources.add(raw.strip())
    return sources


def _update_section_stats(
    section_stats: Dict[str, Dict[str, object]],
    section: str,
    chunk_index: Optional[int],
    chunk_total: Optional[int],
) -> None:
    entry = section_stats.setdefault(section, {"chunk_indices": set(), "chunk_total": None})
    if chunk_index is not None:
        entry["chunk_indices"].add(chunk_index)
    if chunk_total is not None:
        current = entry.get("chunk_total")
        if not isinstance(current, int) or chunk_total > current:
            entry["chunk_total"] = chunk_total


def _finalize_sections(section_stats: Dict[str, Dict[str, object]]) -> Tuple[List[dict], int]:
    results = []
    missing_total = 0
    for section, data in section_stats.items():
        chunk_total = data.get("chunk_total")
        chunk_indices = sorted(data.get("chunk_indices", set()))
        missing = []
        if isinstance(chunk_total, int) and chunk_total > 0:
            expected = set(range(1, chunk_total + 1))
            missing = sorted(expected - set(chunk_indices))
        if missing:
            missing_total += len(missing)
        results.append(
            {
                "section": section,
                "chunk_total": chunk_total,
                "chunk_indices": chunk_indices,
                "missing_chunks": missing,
            }
        )
    return results, missing_total


def main() -> int:
    args = parse_args()
    input_path = Path(args.input).expanduser()
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    output_dir = Path(args.output_dir).expanduser() if args.output_dir else input_path.parent / "teaching_units_by_source"
    report_path = Path(args.report).expanduser() if args.report else input_path.parent / "teaching_units_completeness.json"
    output_dir.mkdir(parents=True, exist_ok=True)

    scan_sources = _scan_index_sources(Path(args.scan_index).expanduser() if args.scan_index else None)
    sources_with_units: Set[str] = set()
    total_units = 0

    per_source_stats: Dict[str, Dict[str, object]] = {}
    source_filenames: Dict[str, str] = {}

    for item in _iter_jsonl(input_path):
        source = _source_key(item)
        sources_with_units.add(source)
        total_units += 1

        output_name = _safe_output_name(source)
        output_path = output_dir / output_name
        source_filenames.setdefault(source, output_name)
        with output_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")

        section = str(item.get("section") or "default")
        chunk_index = item.get("chunk_index")
        chunk_total = item.get("chunk_total")
        if isinstance(chunk_index, str) and chunk_index.isdigit():
            chunk_index = int(chunk_index)
        if isinstance(chunk_total, str) and chunk_total.isdigit():
            chunk_total = int(chunk_total)
        if not isinstance(chunk_index, int):
            chunk_index = None
        if not isinstance(chunk_total, int):
            chunk_total = None

        entry = per_source_stats.setdefault(source, {"units": 0, "sections": {}})
        entry["units"] = int(entry.get("units", 0)) + 1
        _update_section_stats(entry["sections"], section, chunk_index, chunk_total)

    source_reports = {}
    for source, stats in per_source_stats.items():
        sections, missing_chunks = _finalize_sections(stats.get("sections", {}))
        source_reports[source] = {
            "units": stats.get("units", 0),
            "sections": sections,
            "missing_chunks": missing_chunks,
            "filename": source_filenames.get(source, ""),
        }

    sources_missing_units = sorted(scan_sources - sources_with_units) if scan_sources else []
    summary = {
        "sources_total": len(scan_sources) if scan_sources else len(sources_with_units),
        "sources_with_units": len(sources_with_units),
        "sources_missing_units": len(sources_missing_units),
        "unit_records": total_units,
    }

    report_payload = {
        "summary": summary,
        "sources_missing_units": sources_missing_units,
        "sources": source_reports,
        "output_dir": str(output_dir),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report_payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[Teach] Split {total_units} units into {len(sources_with_units)} sources -> {output_dir}")
    print(f"[Teach] Completeness report -> {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
