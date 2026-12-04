from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence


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


def _extract_report_counts(path: Path) -> Dict[str, int]:
    """Count extraction diagnostics without confusing fallbacks with failures."""
    counts = {"failures": 0, "diagnostics": 0, "recoveries": 0}
    if not path.exists():
        return counts
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for raw_line in handle:
            if not raw_line.strip():
                continue
            counts["diagnostics"] += 1
            try:
                payload = json.loads(raw_line)
            except json.JSONDecodeError:
                counts["failures"] += 1
                continue
            if isinstance(payload, dict) and payload.get("recovered") is True:
                counts["recoveries"] += 1
            else:
                counts["failures"] += 1
    return counts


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


def summarize_workspace(workspace: Path) -> Dict[str, object]:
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
    dataset_diff_payload = (dataset_version or {}).get("diff") or {}
    extract_report = _extract_report_counts(extract_errors_path)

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
            "lineage_id": (dataset_version or {}).get("lineage_id"),
        },
        "sources": sources,
        "counts": counts,
        "quality": _quality_summary(quality_report),
        "eval": _eval_summary(eval_report),
        "coverage": _coverage_summary(pipeline_quality),
        "scan": _scan_summary(pipeline_quality),
        "errors": {
            # Keep the historical key, but make it mean unrecovered failures.
            # Successful PDF fallbacks remain visible through the two explicit
            # diagnostic counters below.
            "extract_errors": extract_report["failures"],
            "extract_diagnostics": extract_report["diagnostics"],
            "extract_recoveries": extract_report["recoveries"],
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
        "dataset_diff": {
            "added": dataset_diff_payload.get("added"),
            "removed": dataset_diff_payload.get("removed"),
            "unchanged": dataset_diff_payload.get("unchanged"),
            "limited": dataset_diff_payload.get("limited"),
            "previous_run_id": dataset_diff_payload.get("previous_run_id"),
        },
    }


def render_text(summary: Dict[str, object]) -> str:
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
    if dataset.get("lineage_id"):
        lines.append(f"- lineage_id: {dataset.get('lineage_id')}")

    diff = summary.get("dataset_diff") or {}
    diff_keys = ("added", "removed", "unchanged", "limited", "previous_run_id")
    if any(diff.get(key) is not None for key in diff_keys):
        lines.append("")
        lines.append("Dataset diff vs previous:")
        if diff.get("previous_run_id"):
            lines.append(f"- previous_run_id: {diff.get('previous_run_id')}")
        if diff.get("added") is not None:
            lines.append(f"- added: {diff.get('added')}")
        if diff.get("removed") is not None:
            lines.append(f"- removed: {diff.get('removed')}")
        if diff.get("unchanged") is not None:
            lines.append(f"- unchanged: {diff.get('unchanged')}")
        if diff.get("limited") is not None:
            lines.append(f"- limited: {diff.get('limited')}")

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


def collect_latest_runs(limit: int, *, root: Optional[Path] = None) -> List[Path]:
    target_root = root or PIPELINES_ROOT
    if not target_root.exists():
        return []
    entries = [p for p in target_root.iterdir() if p.is_dir()]
    entries.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return entries[:limit]


def resolve_workspaces(
    *,
    run_ids: Optional[Sequence[str]] = None,
    workspaces: Optional[Sequence[str]] = None,
    latest: int = 0,
    root: Optional[Path] = None,
) -> List[Path]:
    target_root = root or PIPELINES_ROOT
    resolved: List[Path] = []
    if workspaces:
        resolved.extend(Path(p).expanduser() for p in workspaces)
    if run_ids:
        for run_id in run_ids:
            if run_id:
                resolved.append(target_root / str(run_id))
    if not resolved and latest > 0:
        resolved.extend(collect_latest_runs(latest, root=target_root))
    return resolved


def summarize_workspaces(workspaces: Iterable[Path]) -> List[Dict[str, object]]:
    return [summarize_workspace(ws) for ws in workspaces]


def render_summaries(summaries: Sequence[Dict[str, object]]) -> str:
    return "\n\n".join(render_text(item) for item in summaries)
