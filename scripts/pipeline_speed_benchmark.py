#!/usr/bin/env python3
"""Run a throughput-focused benchmark against a pipeline source."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_SOURCE = Path.home() / "Downloads" / "test_daten_mix"
DEFAULT_BENCH_FILE = Path("storage") / "benchmarks" / "pipeline_speed.jsonl"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}


def build_allowlist_file(
    *,
    source: Path,
    subset_size: int,
    min_bytes: int,
    exclude_keywords: list[str],
    target_path: Path,
) -> tuple[Path, int, int]:
    if not source.exists():
        raise FileNotFoundError(f"Allowlist source missing: {source}")
    matches: list[Path] = []
    sorted_paths = sorted(
        path
        for path in source.rglob("*")
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    )
    total_bytes = 0
    for path in sorted_paths:
        lower_path = str(path).lower()
        if any(keyword in lower_path for keyword in exclude_keywords):
            continue
        matches.append(path)
        total_bytes += path.stat().st_size
        if subset_size and len(matches) >= subset_size and total_bytes >= min_bytes:
            break
        if not subset_size and min_bytes and total_bytes >= min_bytes:
            break
        if subset_size and len(matches) >= subset_size and not min_bytes:
            break
    if not matches:
        raise ValueError("No media files found after applying subset filters.")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text("\n".join(str(p) for p in matches), encoding="utf-8")
    if min_bytes and total_bytes < min_bytes:
        raise ValueError(
            f"Allowlist contains {total_bytes} bytes but target is {min_bytes} bytes."
        )
    return target_path, len(matches), total_bytes


def build_pipeline_command(
    *,
    run_id: str,
    source: Path,
    task: str,
    perf_threshold: int,
    allowlist_path: Path | None = None,
    transcribe_device: str = "cuda",
    allow_cpu: bool = False,
    fast_transcribe_compute_type: str = "float32",
    fast_preextract: bool = False,
    fast_preextract_workers: int = 2,
    fast_preextract_hwaccel: str = "auto",
    fast_preextract_allow_fallback: bool = False,
    stop_after: str | None = None,
    code_max_lines: int | None = None,
    code_overlap_lines: int | None = None,
) -> list[str]:
    cmd = [
        sys.executable,
        "scripts/run_chappie.py",
        "--mode",
        "llm-pipeline",
        "--pipeline-task",
        task,
        "--pipeline-source",
        str(source),
        "--pipeline-run-id",
        run_id,
        "--pipeline-auto-verify",
        "--no-run-settings",
        "--pipeline-transcribe",
        "--pipeline-progressive",
        "--pipeline-auto-deny",
        "--pipeline-transcribe-auto-tune",
        "--pipeline-performance-preset",
        "max-performance",
        "--pipeline-performance-large-threshold",
        str(perf_threshold),
        "--pipeline-transcribe-device",
        transcribe_device,
        "--pipeline-fast-transcribe-compute-type",
        fast_transcribe_compute_type,
    ]
    if transcribe_device != "cpu":
        cmd.extend(
            [
                "--pipeline-transcribe-faster-whisper-compute-type",
                "float32",
            ]
        )
    cmd.extend(
        [
        "--pipeline-transcribe-faster-whisper-batch-size",
        "5",
        "--pipeline-transcribe-faster-whisper-beam-size",
        "5",
            "--pipeline-transcribe-faster-whisper-cpu-threads",
            "0",
        ]
    )
    if allow_cpu:
        cmd.append("--allow-cpu")
    if allowlist_path:
        cmd.extend(["--pipeline-allow-file", str(allowlist_path)])
    if stop_after:
        cmd.extend(["--pipeline-stop-after", stop_after])
    if code_max_lines is not None:
        cmd.extend(["--pipeline-code-max-lines", str(code_max_lines)])
    if code_overlap_lines is not None:
        cmd.extend(["--pipeline-code-overlap-lines", str(code_overlap_lines)])
    if fast_preextract:
        cmd.append("--pipeline-fast-transcribe-preextract")
        cmd.extend(
            [
                "--pipeline-fast-transcribe-preextract-workers",
                str(fast_preextract_workers),
            ]
        )
        cmd.extend(
            [
                "--pipeline-fast-transcribe-preextract-hwaccel",
                fast_preextract_hwaccel,
            ]
        )
        if fast_preextract_allow_fallback:
            cmd.append("--pipeline-fast-transcribe-preextract-allow-fallback")
    return cmd


def load_summary(run_id: str) -> dict[str, object]:
    summary_path = Path("storage") / "pipelines" / run_id / "pipeline_summary.json"
    if not summary_path.exists():
        raise FileNotFoundError(f"Pipeline summary not found: {summary_path}")
    return json.loads(summary_path.read_text(encoding="utf-8"))


def write_benchmark_record(
    bench_file: Path,
    *,
    run_id: str,
    duration_seconds: float,
    throughput_mib: float | None,
    bytes_processed: int | None,
    records: int | None,
    auto_deny: dict | None,
    tuning: dict | None,
    command: list[str],
    allowlist_file: str | None,
    allowlist_count: int | None,
    allowlist_bytes: int | None,
) -> None:
    bench_file.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
        "run_id": run_id,
        "duration_seconds": round(duration_seconds, 3),
        "throughput_mib_per_s": throughput_mib,
        "transcribed_bytes": bytes_processed,
        "transcribed_records": records,
        "auto_denylist": auto_deny,
        "transcribe_tuning": tuning,
        "command": " ".join(command),
        "allowlist_file": allowlist_file,
        "allowlist_count": allowlist_count,
        "allowlist_bytes": allowlist_bytes,
    }
    with bench_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def extract_transcribe_stats(summary: dict[str, object]) -> tuple[dict[str, object], float | None, int | None, int | None]:
    stats = summary.get("stats", {})
    fast_stats = stats.get("fast_transcribe") or {}
    throughput = fast_stats.get("throughput_mib_per_s")
    bytes_processed = fast_stats.get("bytes")
    records = fast_stats.get("records")
    transcribe_tuning = stats.get("transcribe_tuning", {})
    auto_deny = stats.get("auto_denylist", {})
    return transcribe_tuning, auto_deny, throughput, bytes_processed, records


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark a pipeline transcribe run.")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Directory with media files to transcribe (default: Downloads/test_daten_mix)",
    )
    parser.add_argument(
        "--run-id",
        help="Pipeline run_id to reuse (default: bench_<timestamp>)",
    )
    parser.add_argument(
        "--task",
        default="Video Benchmark",
        help="Pipeline task description for this benchmark.",
    )
    parser.add_argument(
        "--transcribe-device",
        choices=["auto", "cpu", "cuda"],
        default="cuda",
        help="Device hint for the pipeline transcribe step.",
    )
    parser.add_argument(
        "--allow-cpu",
        action="store_true",
        help="Pass --allow-cpu to the pipeline (required when running on CPU).",
    )
    parser.add_argument(
        "--benchmark-file",
        type=Path,
        default=DEFAULT_BENCH_FILE,
        help="JSONL file to append benchmark metrics to.",
    )
    parser.add_argument(
        "--fast-preextract",
        action="store_true",
        help="Enable fast-transcribe audio pre-extract before benchmarking.",
    )
    parser.add_argument(
        "--fast-preextract-workers",
        type=int,
        default=2,
        help="Concurrent ffmpeg pre-extract workers (default: 2).",
    )
    parser.add_argument(
        "--fast-preextract-hwaccel",
        choices=["auto", "none", "cuda"],
        default="auto",
        help="ffmpeg hwaccel for pre-extract (default: auto).",
    )
    parser.add_argument(
        "--fast-preextract-allow-fallback",
        action="store_true",
        help="Allow fallback to source file if pre-extract/hwaccel fails.",
    )
    parser.add_argument(
        "--stop-after",
        help="Stop the pipeline after a step (e.g. transcribe) to shorten benchmarks.",
    )
    parser.add_argument(
        "--large-threshold",
        type=int,
        default=200,
        help="Threshold for auto max-performance (default: 200 files).",
    )
    parser.add_argument(
        "--allowlist-file",
        type=Path,
        help="Use an existing allowlist file (one media path per line).",
    )
    parser.add_argument(
        "--subset-size",
        type=int,
        default=50,
        help="Collect at least this many files when building an allowlist (default: 50).",
    )
    parser.add_argument(
        "--min-bytes",
        type=int,
        default=1 << 30,
        help="Minimum bytes to collect for the allowlist (default: 1 GiB).",
    )
    parser.add_argument(
        "--exclude-keywords",
        default="",
        help="Comma-separated keywords to skip when auto-building an allowlist (default: none).",
    )
    parser.add_argument(
        "--code-max-lines",
        type=int,
        help="Override code chunk max lines (pipeline flag).",
    )
    parser.add_argument(
        "--code-overlap-lines",
        type=int,
        help="Override code chunk overlap lines (pipeline flag).",
    )
    args = parser.parse_args()

    source = args.source.expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"Benchmark source path missing: {source}")

    run_id = args.run_id or datetime.now(timezone.utc).replace(tzinfo=None).strftime("bench_%Y%m%d_%H%M%S")
    allowlist_info = (None, None, None)
    if args.allowlist_file:
        allowlist_path = args.allowlist_file.expanduser().resolve()
        if not allowlist_path.exists():
            raise FileNotFoundError(f"Allowlist file not found: {allowlist_path}")
        allowlist_info = (str(allowlist_path), None, None)
    else:
        allowlist_path = None
        if args.subset_size or args.min_bytes:
            min_bytes = max(args.min_bytes, 0)
            exclude_keys = [
                keyword.strip().lower()
                for keyword in args.exclude_keywords.split(",")
                if keyword.strip()
            ]
            default_allowlist = Path("storage") / "bench_allowlist.txt"
            allowlist_path, allowlist_count, allowlist_bytes = build_allowlist_file(
                source=source,
                subset_size=max(args.subset_size, 0),
                min_bytes=min_bytes,
                exclude_keywords=exclude_keys,
                target_path=default_allowlist,
            )
            allowlist_info = (
                str(allowlist_path),
                allowlist_count,
                allowlist_bytes,
            )
            print(
                f"[benchmark] Allowlist prepared ({allowlist_count} files, "
                f"{allowlist_bytes / 1024**2:.1f} MiB) -> {allowlist_path}"
            )
        else:
            allowlist_info = (None, None, None)

    allow_cpu_flag = args.allow_cpu or args.transcribe_device == "cpu"
    fast_compute_type = "float32"
    cmd = build_pipeline_command(
        run_id=run_id,
        source=source,
        task=args.task,
        perf_threshold=args.large_threshold,
        allowlist_path=Path(allowlist_path) if allowlist_path else None,
        transcribe_device=args.transcribe_device,
        allow_cpu=allow_cpu_flag,
        fast_transcribe_compute_type=fast_compute_type,
        fast_preextract=args.fast_preextract,
        fast_preextract_workers=args.fast_preextract_workers,
        fast_preextract_hwaccel=args.fast_preextract_hwaccel,
        fast_preextract_allow_fallback=args.fast_preextract_allow_fallback,
        stop_after=args.stop_after,
        code_max_lines=args.code_max_lines,
        code_overlap_lines=args.code_overlap_lines,
    )

    print(f"[benchmark] Running pipeline {run_id} -> source={source}")
    print(f"[benchmark] Command: {' '.join(shlex.quote(arg) for arg in cmd)}")
    start = time.monotonic()
    subprocess.run(cmd, check=True)
    duration = time.monotonic() - start

    summary = load_summary(run_id)
    tuning, auto_deny, throughput, bytes_processed, records = extract_transcribe_stats(summary)
    print(f"[benchmark] Completed in {duration:.1f}s; throughput={throughput} MiB/s over {records} record(s)")

    write_benchmark_record(
        args.benchmark_file,
        run_id=run_id,
        duration_seconds=duration,
        throughput_mib=throughput,
        bytes_processed=bytes_processed,
        records=records,
        auto_deny=auto_deny,
        tuning=tuning,
        command=cmd,
        allowlist_file=allowlist_info[0],
        allowlist_count=allowlist_info[1],
        allowlist_bytes=allowlist_info[2],
    )


if __name__ == "__main__":
    main()
