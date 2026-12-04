#!/usr/bin/env python3
"""
Compare training reports/evaluation summaries to catch regressions.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_workspace(value: str) -> Tuple[Path, Dict[str, Any]]:
    path = Path(value).expanduser()
    summary = path
    if path.is_dir():
        summary = path / "pipeline_summary.json"
    if not summary.exists():
        raise FileNotFoundError(f"Missing pipeline summary: {summary}")
    payload = _load_json(summary)
    if not isinstance(payload, dict):
        raise ValueError(f"Invalid summary: {summary}")
    return summary, payload


def _resolve_report(value: Optional[str], workspace: Optional[str], key: str) -> Optional[Path]:
    if value:
        path = Path(value).expanduser()
        if not path.exists():
            raise FileNotFoundError(path)
        return path
    if workspace:
        _, payload = _resolve_workspace(workspace)
        outputs = payload.get("outputs") or {}
        candidate = outputs.get(key)
        if candidate:
            path = Path(str(candidate)).expanduser()
            if path.exists():
                return path
    return None


def _diff_fields(
    report_a: Dict[str, Any],
    report_b: Dict[str, Any],
    *,
    allow_dataset_mismatch: bool,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    keys = [
        "dataset_sha256",
        "determinism",
        "seed",
        "curriculum_mode",
        "curriculum_difficulty_order",
        "shuffle",
        "min_text_chars",
        "dedup_text",
        "group_by_length",
        "attn_implementation",
        "sdpa_kernel",
        "enable_xformers",
        "max_seq_length",
        "batch_size",
        "grad_accum",
        "epochs",
        "learning_rate",
    ]
    diffs: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for key in keys:
        a_val = report_a.get(key)
        b_val = report_b.get(key)
        if a_val != b_val:
            entry = {"field": key, "a": a_val, "b": b_val}
            if key == "dataset_sha256" and allow_dataset_mismatch:
                warnings.append(f"Dataset hash differs (allowed): {a_val} vs {b_val}")
            else:
                diffs.append(entry)
    return diffs, warnings


def _diff_eval(
    eval_a: Optional[Dict[str, Any]],
    eval_b: Optional[Dict[str, Any]],
    *,
    max_avg_chars_delta: float,
    max_avg_tokens_delta: float,
    max_records_delta: int,
    max_text_records_delta: int,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    if not eval_a or not eval_b:
        return [], []
    diffs: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for key, limit in (
        ("avg_chars", max_avg_chars_delta),
        ("avg_tokens", max_avg_tokens_delta),
    ):
        a_val = float(eval_a.get(key) or 0)
        b_val = float(eval_b.get(key) or 0)
        delta = abs(a_val - b_val)
        if delta > limit:
            diffs.append({"field": key, "a": a_val, "b": b_val, "delta": delta})
    for key, limit in (
        ("records", max_records_delta),
        ("text_records", max_text_records_delta),
    ):
        a_val = int(eval_a.get(key) or 0)
        b_val = int(eval_b.get(key) or 0)
        delta = abs(a_val - b_val)
        if delta > limit:
            diffs.append({"field": key, "a": a_val, "b": b_val, "delta": delta})
    return diffs, warnings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare training/eval reports")
    parser.add_argument("--report-a", help="Path to training_report.json (A)")
    parser.add_argument("--report-b", help="Path to training_report.json (B)")
    parser.add_argument("--eval-a", help="Path to eval_report.json (A)")
    parser.add_argument("--eval-b", help="Path to eval_report.json (B)")
    parser.add_argument("--workspace-a", help="Pipeline workspace A (find reports automatically)")
    parser.add_argument("--workspace-b", help="Pipeline workspace B (find reports automatically)")
    parser.add_argument(
        "--allow-different-dataset",
        action="store_true",
        help="Allow different dataset hashes without failing.",
    )
    parser.add_argument(
        "--max-avg-chars-delta",
        type=float,
        default=0.0,
        help="Allowed delta for avg_chars (default: 0).",
    )
    parser.add_argument(
        "--max-avg-tokens-delta",
        type=float,
        default=0.0,
        help="Allowed delta for avg_tokens (default: 0).",
    )
    parser.add_argument(
        "--max-records-delta",
        type=int,
        default=0,
        help="Allowed delta for record count (default: 0).",
    )
    parser.add_argument(
        "--max-text-records-delta",
        type=int,
        default=0,
        help="Allowed delta for text_records count (default: 0).",
    )
    parser.add_argument(
        "--out",
        help="Write diff report JSON to this path.",
    )
    parser.add_argument(
        "--strict",
        dest="strict",
        action="store_true",
        help="Exit non-zero if any differences exceed thresholds (default).",
    )
    parser.add_argument(
        "--no-strict",
        dest="strict",
        action="store_false",
        help="Do not exit non-zero on differences.",
    )
    parser.set_defaults(strict=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report_a_path = _resolve_report(args.report_a, args.workspace_a, "training_report")
    report_b_path = _resolve_report(args.report_b, args.workspace_b, "training_report")
    if not report_a_path or not report_b_path:
        print("[TrainEval] Missing training reports. Provide --report-a/--report-b or workspaces.", file=sys.stderr)
        return 2

    eval_a_path = _resolve_report(args.eval_a, args.workspace_a, "eval_report")
    eval_b_path = _resolve_report(args.eval_b, args.workspace_b, "eval_report")

    report_a = _load_json(report_a_path)
    report_b = _load_json(report_b_path)
    eval_a = _load_json(eval_a_path) if eval_a_path else None
    eval_b = _load_json(eval_b_path) if eval_b_path else None

    diff_fields, warnings = _diff_fields(
        report_a,
        report_b,
        allow_dataset_mismatch=args.allow_different_dataset,
    )
    eval_diffs, eval_warnings = _diff_eval(
        eval_a,
        eval_b,
        max_avg_chars_delta=args.max_avg_chars_delta,
        max_avg_tokens_delta=args.max_avg_tokens_delta,
        max_records_delta=args.max_records_delta,
        max_text_records_delta=args.max_text_records_delta,
    )
    warnings.extend(eval_warnings)
    if args.strict and (eval_a_path is None or eval_b_path is None):
        eval_diffs.append(
            {
                "field": "eval_report_missing",
                "a": str(eval_a_path) if eval_a_path else None,
                "b": str(eval_b_path) if eval_b_path else None,
                "delta": None,
            }
        )

    payload = {
        "report_a": str(report_a_path),
        "report_b": str(report_b_path),
        "eval_a": str(eval_a_path) if eval_a_path else None,
        "eval_b": str(eval_b_path) if eval_b_path else None,
        "diffs": diff_fields,
        "eval_diffs": eval_diffs,
        "warnings": warnings,
        "ok": not diff_fields and not eval_diffs,
    }

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        print(f"[TrainEval] Wrote diff report: {out_path}")

    if diff_fields:
        print("[TrainEval] Differences detected:")
        for entry in diff_fields:
            print(f"- {entry['field']}: {entry.get('a')} -> {entry.get('b')}")
    if eval_diffs:
        print("[TrainEval] Eval differences detected:")
        for entry in eval_diffs:
            print(
                f"- {entry['field']}: {entry.get('a')} -> {entry.get('b')} (delta={entry.get('delta')})"
            )
    for warning in warnings:
        print(f"[TrainEval] WARNING: {warning}", file=sys.stderr)

    if args.strict and (diff_fields or eval_diffs):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
