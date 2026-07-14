#!/usr/bin/env python3
"""
Generate a pipeline quality report with coverage and missing/skipped sources.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Iterable, List, Optional, Set


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate pipeline quality report")
    parser.add_argument("--workspace", required=True, help="Pipeline workspace directory")
    parser.add_argument(
        "--output",
        help="Output report path (default: <workspace>/pipeline_quality_report.json)",
    )
    return parser.parse_args()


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


def _load_sources_from_jsonl(path: Path, keys: List[str]) -> Set[str]:
    sources: Set[str] = set()
    if not path.exists():
        return sources
    for item in _iter_jsonl(path):
        for key in keys:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                sources.add(value.strip())
                break
    return sources


def _load_sources_from_dir(path: Path, keys: List[str]) -> Set[str]:
    sources: Set[str] = set()
    if not path.exists() or not path.is_dir():
        return sources
    for file_path in sorted(path.glob("*.jsonl")):
        sources |= _load_sources_from_jsonl(file_path, keys)
    return sources


def _coverage_report(scan_sources: Set[str], stage_sources: Set[str]) -> dict:
    missing = sorted(scan_sources - stage_sources)
    extra = sorted(stage_sources - scan_sources)
    total = len(scan_sources)
    covered = len(stage_sources)
    coverage = round((covered / total) * 100, 2) if total else 0.0
    return {
        "total_sources": total,
        "covered_sources": covered,
        "coverage_percent": coverage,
        "missing_sources": missing,
        "extra_sources": extra,
    }


def _load_text_file(path: Path) -> List[str]:
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip()]


def main() -> int:
    args = parse_args()
    workspace = Path(args.workspace).expanduser().resolve()
    if not workspace.exists():
        raise FileNotFoundError(workspace)

    output_path = Path(args.output).expanduser() if args.output else workspace / "pipeline_quality_report.json"

    scan_raw = workspace / "scan_index_raw.jsonl"
    scan_filtered = workspace / "scan_index.jsonl"
    scan_sources_raw = _load_sources_from_jsonl(scan_raw, ["path", "name"]) if scan_raw.exists() else set()
    scan_sources = _load_sources_from_jsonl(scan_filtered, ["path", "name"])

    extracted_path = workspace / "extracted_text.jsonl"
    extracted_dir = workspace / "extracted_text"
    extracted_sources = _load_sources_from_jsonl(extracted_path, ["source_path", "path"]) if extracted_path.exists() else _load_sources_from_dir(extracted_dir, ["source_path", "path"])

    transcribed_path = workspace / "transcribed_text_merged.jsonl"
    transcribed_dir = workspace / "transcribed_text"
    transcribed_sources = _load_sources_from_jsonl(transcribed_path, ["source_path", "path"]) if transcribed_path.exists() else _load_sources_from_dir(transcribed_dir, ["source_path", "path"])

    teaching_units_path = workspace / "teaching_units.jsonl"
    teach_sources = _load_sources_from_jsonl(teaching_units_path, ["source", "source_path", "path"])

    training_ready_path = workspace / "training_ready_units.jsonl"
    training_ready_sources = _load_sources_from_jsonl(training_ready_path, ["source", "source_path", "path"])

    denylist_path = workspace / "transcribe_denylist.txt"
    denylist_entries = _load_text_file(denylist_path)

    scan_filter_report_path = workspace / "scan_filter_report.json"
    scan_filter_report = None
    if scan_filter_report_path.exists():
        try:
            scan_filter_report = json.loads(scan_filter_report_path.read_text(encoding="utf-8"))
        except Exception:
            scan_filter_report = None

    report = {
        "workspace": str(workspace),
        "scan": {
            "raw_sources": len(scan_sources_raw) if scan_sources_raw else 0,
            "filtered_sources": len(scan_sources),
            "dropped_sources": sorted(scan_sources_raw - scan_sources) if scan_sources_raw else [],
            "filter_report": scan_filter_report,
        },
        "coverage": {
            "extract": _coverage_report(scan_sources, extracted_sources),
            "transcribe": _coverage_report(scan_sources, transcribed_sources),
            "teach": _coverage_report(scan_sources, teach_sources),
            "training_ready": _coverage_report(scan_sources, training_ready_sources),
        },
        "denylist": {
            "path": str(denylist_path) if denylist_entries else "",
            "count": len(denylist_entries),
            "entries": denylist_entries,
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[Quality] Report -> {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
