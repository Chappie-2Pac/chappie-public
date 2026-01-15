#!/usr/bin/env python3
"""
Dataset explorer: summarize coverage/quality/eval/lineage for pipeline runs.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional


ROOT = Path(__file__).resolve().parents[1]
PIPELINES_ROOT = ROOT / "storage" / "pipelines"


def _read_json(path: Path) -> Optional[Dict[str, object]]:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(payload, dict):
        return payload
    return None


def _count_jsonl(path: Path) -> int:
    if not path.exists():
        return 0
    count = 0
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.strip():
                count += 1
    return count


def _format_bytes(value: Optional[int]) -> str:
    if value is None:
        return "-"
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(value)
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{value} B"


def _pick_outputs(summary: Optional[Dict[str, object]]) -> Dict[str, str]:
    if not summary:
        return {}
    outputs = summary.get("outputs") or {}
    if isinstance(outputs, dict):
        return {k: str(v) for k, v in outputs.items() if v}
    return {}


def _extract_sources(lineage: Optional[Dict[str, object]]) -> List[str]:
    if not lineage:
        return []
    sources = lineage.get("sources") or []
    if isinstance(sources, list):
        return [str(item) for item in sources if str(item)]
    return []


def _coverage_summary(payload: Optional[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    if not payload:
        return {}
    coverage = payload.get("coverage") or {}
    if not isinstance(coverage, dict):
        return {}
    summary = {}
    for key, value in coverage.items():
        if not isinstance(value, dict):
            continue
        total = value.get("total_sources")
        covered = value.get("covered_sources")
        percent = value.get("coverage_percent")
        summary[key] = {
            "total": total,
            "covered": covered,
            "coverage_percent": percent,
        }
    return summary


def _scan_summary(payload: Optional[Dict[str, object]]) -> Dict[str, object]:
    if not payload:
        return {}
    scan = payload.get("scan") or {}
    if not isinstance(scan, dict):
        return {}
    filter_report = scan.get("filter_report") or {}
    if not isinstance(filter_report, dict):
        filter_report = {}
    deny_patterns = filter_report.get("deny_patterns") or []
    return {
        "raw_sources": scan.get("raw_sources"),
        "filtered_sources": scan.get("filtered_sources"),
        "dropped_sources": len(scan.get("dropped_sources") or []),
        "filter_total": filter_report.get("total"),
        "filter_kept": filter_report.get("kept"),
        "filter_dropped_allow": filter_report.get("dropped_allow"),
        "filter_dropped_deny": filter_report.get("dropped_deny"),
        "deny_patterns": len(deny_patterns) if isinstance(deny_patterns, list) else None,
    }


def _quality_summary(payload: Optional[Dict[str, object]]) -> Dict[str, object]:
    if not payload:
        return {}
    return {
        "total": payload.get("total"),
        "kept": payload.get("kept"),
        "dropped_short": payload.get("dropped_short"),
        "dropped_long": payload.get("dropped_long"),
        "dropped_duplicate": payload.get("dropped_duplicate"),
        "dropped_language": payload.get("dropped_language"),
        "dropped_keyword": payload.get("dropped_keyword"),
        "keyword_missing": payload.get("keyword_missing"),
    }


def _eval_summary(payload: Optional[Dict[str, object]]) -> Dict[str, object]:
    if not payload:
        return {}
    return {
        "records": payload.get("records"),
        "text_records": payload.get("text_records"),
        "avg_chars": payload.get("avg_chars"),
        "avg_tokens": payload.get("avg_tokens"),
        "min_chars": payload.get("min_chars"),
        "max_chars": payload.get("max_chars"),
        "language_counts": payload.get("language_counts"),
        "limited": payload.get("limited"),
    }


def _extract_counts(summary: Optional[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    if not summary:
        return {}
    counts = summary.get("counts") or {}
    if isinstance(counts, dict):
        return {str(k): v for k, v in counts.items() if isinstance(v, dict)}
    return {}


def _summarize_workspace(workspace: Path) -> Dict[str, object]:
    summary_path = workspace / "pipeline_summary.json"
    summary = _read_json(summary_path)
    outputs = _pick_outputs(summary)

    dataset_version_path = workspace / "dataset_version.json"
    dataset_version = _read_json(dataset_version_path)
    lineage = dataset_version.get("lineage") if dataset_version else None
    sources = _extract_sources(lineage if isinstance(lineage, dict) else None)

    quality_report = _read_json(workspace / "quality_report.json")
    eval_report = _read_json(workspace / "eval_report.json")
    pipeline_quality = _read_json(workspace / "pipeline_quality_report.json")

    extract_errors_path = Path(outputs.get("extract_errors", workspace / "extract_errors.jsonl"))
    subtitle_missing_path = Path(outputs.get("subtitle_missing", workspace / "subtitle_missing.jsonl"))
    subtitle_audit_path = Path(outputs.get("subtitle_audit", workspace / "subtitle_audit.jsonl"))

    training_report_path = Path(outputs.get("training_report", ""))
    if not training_report_path.exists():
        training_report_path = workspace / "training_report.json"
    training_report = _read_json(training_report_path) if training_report_path.exists() else None

    counts = _extract_counts(summary)

    return {
        "run_id": (summary or {}).get("run_id") or workspace.name,
        "task": (summary or {}).get("task"),
        "state": (summary or {}).get("state"),
        "steps_run": len((summary or {}).get("steps_run") or []),
        "steps_skipped": len((summary or {}).get("steps_skipped") or []),
        "workspace": str(workspace),
        "dataset_version": {
            "path": str(dataset_version_path) if dataset_version else None,
            "records": (dataset_version or {}).get("dataset_records"),
            "bytes": (dataset_version or {}).get("dataset_bytes"),
            "sha256": (dataset_version or {}).get("dataset_sha256"),
            "created_at": (dataset_version or {}).get("created_at"),
        },
        "sources": sources,
        "counts": counts,
        "quality": _quality_summary(quality_report),
        "eval": _eval_summary(eval_report),
        "coverage": _coverage_summary(pipeline_quality),
        "scan": _scan_summary(pipeline_quality),
        "errors": {
            "extract_errors": _count_jsonl(extract_errors_path) if extract_errors_path else 0,
            "subtitle_missing": _count_jsonl(subtitle_missing_path) if subtitle_missing_path else 0,
            "subtitle_audit": _count_jsonl(subtitle_audit_path) if subtitle_audit_path else 0,
        },
        "training_report": {
            "path": str(training_report_path) if training_report else None,
            "engine": (training_report or {}).get("engine"),
            "status": (training_report or {}).get("status"),
            "determinism": (training_report or {}).get("determinism"),
            "seed": (training_report or {}).get("seed"),
        },
    }


def _render_text(summary: Dict[str, object]) -> str:
    lines = ["== Dataset Explorer =="]
    lines.append(f"run_id: {summary.get('run_id')}")
    if summary.get("task"):
        lines.append(f"task: {summary.get('task')}")
    if summary.get("state"):
        lines.append(f"state: {summary.get('state')}")
    lines.append(f"steps: run={summary.get('steps_run')} skipped={summary.get('steps_skipped')}")
    lines.append(f"workspace: {summary.get('workspace')}")

    dataset = summary.get("dataset_version") or {}
    lines.append("")
    lines.append("Dataset:")
    lines.append(f"- records: {dataset.get('records')}")
    lines.append(f"- bytes: {_format_bytes(dataset.get('bytes'))}")
    lines.append(f"- sha256: {dataset.get('sha256')}")
    if dataset.get("created_at"):
        lines.append(f"- created_at: {dataset.get('created_at')}")

    sources = summary.get("sources") or []
    if isinstance(sources, list):
        lines.append("")
        lines.append(f"Sources: {len(sources)}")
        for src in sources[:3]:
            lines.append(f"- {src}")
        if len(sources) > 3:
            lines.append(f"... +{len(sources) - 3} more")

    counts = summary.get("counts") or {}
    if isinstance(counts, dict) and counts:
        lines.append("")
        lines.append("Counts:")
        for key in sorted(counts.keys()):
            record = counts.get(key) or {}
            lines.append(f"- {key}: {record.get('records')}")

    quality = summary.get("quality") or {}
    if any(quality.values()):
        lines.append("")
        lines.append("Quality gate:")
        for key in (
            "total",
            "kept",
            "dropped_short",
            "dropped_long",
            "dropped_duplicate",
            "dropped_language",
            "dropped_keyword",
            "keyword_missing",
        ):
            if quality.get(key) is not None:
                lines.append(f"- {key}: {quality.get(key)}")

    eval_data = summary.get("eval") or {}
    if any(eval_data.values()):
        lines.append("")
        lines.append("Eval:")
        for key in (
            "records",
            "text_records",
            "avg_chars",
            "avg_tokens",
            "min_chars",
            "max_chars",
        ):
            if eval_data.get(key) is not None:
                lines.append(f"- {key}: {eval_data.get(key)}")
        langs = eval_data.get("language_counts")
        if isinstance(langs, dict) and langs:
            top = ", ".join(f"{k}:{v}" for k, v in list(langs.items())[:5])
            lines.append(f"- languages: {top}")

    coverage = summary.get("coverage") or {}
    if isinstance(coverage, dict) and coverage:
        lines.append("")
        lines.append("Coverage:")
        for key in sorted(coverage.keys()):
            item = coverage.get(key) or {}
            lines.append(
                f"- {key}: {item.get('coverage_percent')}% "
                f"({item.get('covered')}/{item.get('total')})"
            )

    scan = summary.get("scan") or {}
    if any(scan.values()):
        lines.append("")
        lines.append("Scan:")
        lines.append(
            f"- raw={scan.get('raw_sources')} filtered={scan.get('filtered_sources')} "
            f"dropped={scan.get('dropped_sources')}"
        )
        lines.append(
            f"- filter kept={scan.get('filter_kept')} total={scan.get('filter_total')} "
            f"dropped_allow={scan.get('filter_dropped_allow')} dropped_deny={scan.get('filter_dropped_deny')}"
        )
        if scan.get("deny_patterns") is not None:
            lines.append(f"- deny_patterns: {scan.get('deny_patterns')}")

    errors = summary.get("errors") or {}
    lines.append("")
    lines.append("Errors:")
    lines.append(f"- extract_errors: {errors.get('extract_errors')}")
    lines.append(f"- subtitle_missing: {errors.get('subtitle_missing')}")
    lines.append(f"- subtitle_audit: {errors.get('subtitle_audit')}")

    training_report = summary.get("training_report") or {}
    if training_report.get("path"):
        lines.append("")
        lines.append("Training report:")
        lines.append(f"- engine: {training_report.get('engine')}")
        lines.append(f"- status: {training_report.get('status')}")
        lines.append(f"- determinism: {training_report.get('determinism')}")
        lines.append(f"- seed: {training_report.get('seed')}")

    return "\n".join(lines)


def _collect_latest_runs(limit: int) -> List[Path]:
    if not PIPELINES_ROOT.exists():
        return []
    entries = [p for p in PIPELINES_ROOT.iterdir() if p.is_dir()]
    entries.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return entries[:limit]


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize pipeline datasets.")
    parser.add_argument("--run-id", action="append", help="Pipeline run id.")
    parser.add_argument("--workspace", action="append", help="Pipeline workspace path.")
    parser.add_argument(
        "--latest",
        type=int,
        default=0,
        help="Use N latest pipeline runs when no run id/workspace is provided.",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    parser.add_argument("--out", help="Write output to file.")
    args = parser.parse_args()

    workspaces: List[Path] = []
    if args.workspace:
        workspaces.extend(Path(p).expanduser() for p in args.workspace)
    if args.run_id:
        workspaces.extend(PIPELINES_ROOT / rid for rid in args.run_id)
    if not workspaces and args.latest > 0:
        workspaces.extend(_collect_latest_runs(args.latest))
    if not workspaces:
        raise SystemExit("Provide --run-id/--workspace or --latest.")

    summaries = [_summarize_workspace(ws) for ws in workspaces]
    if args.json:
        payload = summaries[0] if len(summaries) == 1 else summaries
        text = json.dumps(payload, ensure_ascii=True, indent=2)
    else:
        text = "\n\n".join(_render_text(item) for item in summaries)

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
        print(f"[DatasetExplorer] Wrote {out_path}")
    else:
        print(text)


if __name__ == "__main__":
    main()
