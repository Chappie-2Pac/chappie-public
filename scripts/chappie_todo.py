#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.event_log import append_event
from chappie_core.settings_store import SETTINGS_PATH, load_settings
from chappie_core.system_probe import is_gpu_busy


@dataclass
class TodoTask:
    task_id: str
    label: str
    command: List[str]
    requires_gpu: bool = False
    allow_parallel: bool = True
    enabled: bool = True
    env: Dict[str, str] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)


@dataclass
class RunningTask:
    spec: TodoTask
    process: subprocess.Popen
    log_path: Path
    started_at: float


def _log_event(path: Path, payload: Dict[str, Any]) -> None:
    append_event(path, payload)


def _normalize_command(command: Any) -> List[str]:
    if isinstance(command, list):
        return [str(item) for item in command if str(item).strip()]
    if isinstance(command, str):
        return [item for item in shlex.split(command) if item.strip()]
    return []


def _default_plan() -> Dict[str, Any]:
    return {
        "mode": "max-performance",
        "max_parallel": None,
        "max_gpu_parallel": 1,
        "stop_on_error": False,
        "log_dir": "storage/todo/logs",
        "event_log": "storage/todo/todo_events.jsonl",
        "tasks": [
            {
                "id": "kb-refresh-docs-code",
                "label": "KB refresh (docs + code)",
                "command": ["python", "scripts/kb_refresh.py", "--docs", "--code"],
                "requires_gpu": False,
                "allow_parallel": True,
                "enabled": False,
                "notes": [
                    "Builds docs + code KBs in storage/llm.",
                    "Enable after large doc/code changes.",
                ],
            },
            {
                "id": "kb-verify-docs-code",
                "label": "KB verify outputs (docs + code)",
                "command": ["python", "scripts/kb_refresh.py", "--docs", "--code", "--verify-only"],
                "requires_gpu": False,
                "allow_parallel": True,
                "enabled": False,
                "notes": [
                    "Verifies KB output files exist and are non-empty.",
                ],
            },
        ],
    }


def _load_plan(path: Path) -> Dict[str, Any]:
    if not path.exists():
        payload = _default_plan()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        print(f"[Todo] Created default plan: {path}")
        print("[Todo] Add tasks to enable the todo runner.")
        return payload
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Todo plan must be a JSON object.")
    return payload


@dataclass
class TodoIssue:
    task_id: str
    level: str
    message: str


def _print_issues(issues: List[TodoIssue]) -> None:
    if not issues:
        print("Todo plan: no issues detected.")
        return
    errors = [issue for issue in issues if issue.level == "error"]
    warnings = [issue for issue in issues if issue.level == "warn"]
    print(f"Todo plan: {len(errors)} errors, {len(warnings)} warnings")
    for issue in issues:
        level = issue.level.upper()
        print(f"- {level} {issue.task_id}: {issue.message}")


def _is_placeholder(value: str) -> bool:
    token = (value or "").strip().upper()
    return token.startswith(("PATH_TO_", "REPLACE_", "TODO_", "CHANGEME"))


def _is_url(value: str) -> bool:
    parsed = urlparse(value)
    return bool(parsed.scheme and parsed.scheme not in {"file"})


def _resolve_path(value: str) -> Path:
    raw = Path(value)
    if raw.is_absolute():
        return raw
    return (ROOT / raw).resolve()


def _detect_missing_paths(task: TodoTask) -> Tuple[List[str], List[str]]:
    missing: List[str] = []
    placeholders: List[str] = []
    args = task.command
    for idx, arg in enumerate(args):
        if _is_placeholder(arg):
            placeholders.append(arg)
        if arg in {"--source", "--pipeline-source", "--pipeline-inbox", "--pipeline-curator-root"}:
            if idx + 1 >= len(args):
                continue
            candidate = args[idx + 1]
            if not candidate or _is_placeholder(candidate) or _is_url(candidate):
                continue
            path = _resolve_path(candidate)
            if not path.exists():
                missing.append(str(path))
    return missing, placeholders


def _validate_tasks(tasks: List[TodoTask]) -> List[TodoIssue]:
    issues: List[TodoIssue] = []
    for task in tasks:
        if not task.command:
            continue
        missing_paths, placeholders = _detect_missing_paths(task)
        if placeholders:
            issues.append(
                TodoIssue(
                    task_id=task.task_id,
                    level="warn",
                    message="Placeholders found (set real paths before enabling).",
                )
            )
        for missing in missing_paths:
            issues.append(
                TodoIssue(
                    task_id=task.task_id,
                    level="warn",
                    message=f"Missing path: {missing}",
                )
            )

        first = task.command[0]
        if first in {"python", "python3", sys.executable} and len(task.command) > 1:
            script = task.command[1]
            if script == "-c":
                continue
            candidate = _resolve_path(script)
            if not candidate.exists():
                issues.append(
                    TodoIssue(
                        task_id=task.task_id,
                        level="error",
                        message=f"Missing script: {candidate}",
                    )
                )
        elif first.endswith(".py") or first.startswith("./"):
            candidate = _resolve_path(first)
            if not candidate.exists():
                issues.append(
                    TodoIssue(
                        task_id=task.task_id,
                        level="error",
                        message=f"Missing script: {candidate}",
                    )
                )
    return issues


def _parse_tasks(payload: Dict[str, Any]) -> List[TodoTask]:
    tasks = []
    raw_items = payload.get("tasks") or []
    counter = 0
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        command = _normalize_command(raw.get("command"))
        if not command:
            continue
        counter += 1
        task_id = str(raw.get("id") or raw.get("task_id") or f"task_{counter:02d}").strip()
        label = str(raw.get("label") or task_id).strip()
        task = TodoTask(
            task_id=task_id,
            label=label,
            command=command,
            requires_gpu=bool(raw.get("requires_gpu", False)),
            allow_parallel=bool(raw.get("allow_parallel", True)),
            enabled=bool(raw.get("enabled", True)),
            env={str(k): str(v) for k, v in (raw.get("env") or {}).items() if str(k).strip()},
            notes=[str(item) for item in (raw.get("notes") or []) if str(item).strip()],
        )
        tasks.append(task)
    return tasks


def _resolve_int(value: Optional[int], fallback: int) -> int:
    if value is None:
        return fallback
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _auto_parallel(mode: str) -> int:
    cpu_count = os.cpu_count() or 1
    if mode == "max-performance":
        return max(1, cpu_count - 1)
    return 1




def _normalize_parallel_limit(value: Optional[int]) -> Optional[int]:
    if value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    if parsed <= 0:
        return None
    return parsed


def _task_env(base: Dict[str, str], overlay: Dict[str, str]) -> Dict[str, str]:
    merged = dict(base)
    for key, value in overlay.items():
        if key:
            merged[key] = value
    return merged


def _start_task(spec: TodoTask, *, log_dir: Path, run_id: str) -> RunningTask:
    log_dir.mkdir(parents=True, exist_ok=True)
    safe_id = spec.task_id.replace("/", "_")
    log_path = log_dir / f"{run_id}_{safe_id}.log"
    log_handle = log_path.open("w", encoding="utf-8")
    env = _task_env(os.environ.copy(), spec.env)
    process = subprocess.Popen(
        spec.command,
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        env=env,
        start_new_session=True,
    )
    return RunningTask(spec=spec, process=process, log_path=log_path, started_at=time.time())


def _summarize_task(task: TodoTask) -> str:
    flags = []
    if task.requires_gpu:
        flags.append("gpu")
    if not task.allow_parallel:
        flags.append("solo")
    if not task.enabled:
        flags.append("disabled")
    flag_text = f" ({', '.join(flags)})" if flags else ""
    return f"{task.task_id}: {task.label}{flag_text}"


def _print_task_list(tasks: List[TodoTask]) -> None:
    if not tasks:
        print("No todo tasks.")
        return
    print("Todo tasks:")
    for task in tasks:
        print(f"- {_summarize_task(task)}")


def parse_args(settings: Dict[str, Any]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Todo Runner")
    parser.add_argument("--plan", help="Path to todo plan JSON")
    parser.add_argument(
        "--mode",
        choices=["max-performance", "stable"],
        help="Scheduling mode (default from settings)",
    )
    parser.add_argument("--max-parallel", type=int, help="Max parallel non-GPU tasks")
    parser.add_argument("--max-gpu-parallel", type=int, help="Max parallel GPU tasks")
    parser.add_argument("--skip-gpu", action="store_true", help="Skip GPU tasks")
    parser.add_argument(
        "--skip-gpu-if-busy",
        action="store_true",
        help="Skip GPU tasks when GPU utilization is above threshold",
    )
    parser.add_argument(
        "--gpu-busy-threshold",
        type=int,
        help="GPU utilization percent threshold for skip-gpu-if-busy",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print plan + exit")
    parser.add_argument("--list", action="store_true", help="List tasks + exit")
    parser.add_argument("--check", action="store_true", help="Validate plan + exit")
    parser.add_argument("--fail-on-warn", action="store_true", help="Exit non-zero on warnings")
    parser.add_argument("--stop-on-error", action="store_true", help="Stop scheduling on first failure")
    defaults = settings or {}
    parser.set_defaults(
        plan=defaults.get("todo_plan_path") or "storage/todo/pipeline_todo.json",
        mode=defaults.get("todo_mode") or "max-performance",
        max_parallel=defaults.get("todo_max_parallel"),
        max_gpu_parallel=defaults.get("todo_max_gpu_parallel"),
        skip_gpu_if_busy=defaults.get("todo_skip_gpu_if_busy", False),
        gpu_busy_threshold=defaults.get("todo_gpu_busy_threshold", 70),
    )
    return parser.parse_args()


def main() -> int:
    settings = load_settings(SETTINGS_PATH)
    args = parse_args(settings)
    plan_path = Path(str(args.plan)).expanduser()
    payload = _load_plan(plan_path)
    tasks = _parse_tasks(payload)
    issues = _validate_tasks(tasks)
    if args.list:
        _print_task_list(tasks)
        return 0
    if args.check:
        _print_issues(issues)
        if any(issue.level == "error" for issue in issues):
            return 1
        if issues and args.fail_on_warn:
            return 2
        return 0
    if args.dry_run:
        _print_task_list(tasks)
        return 0

    if issues:
        _print_issues(issues)

    mode = str(args.mode or payload.get("mode") or "max-performance")
    max_parallel = _normalize_parallel_limit(args.max_parallel)
    if max_parallel is None:
        max_parallel = _normalize_parallel_limit(payload.get("max_parallel"))
    max_parallel = _resolve_int(max_parallel, _auto_parallel(mode))
    max_gpu_parallel = _normalize_parallel_limit(args.max_gpu_parallel)
    if max_gpu_parallel is None:
        max_gpu_parallel = _normalize_parallel_limit(payload.get("max_gpu_parallel"))
    max_gpu_parallel = _resolve_int(max_gpu_parallel, 1)
    stop_on_error = bool(args.stop_on_error or payload.get("stop_on_error", False))

    run_id = time.strftime("%Y%m%d_%H%M%S", time.gmtime()) + "_" + uuid.uuid4().hex[:6]
    log_dir = Path(payload.get("log_dir") or "storage/todo/logs")
    event_log = Path(payload.get("event_log") or "storage/todo/todo_events.jsonl")

    _log_event(event_log, {"event": "todo_start", "run_id": run_id, "plan": str(plan_path)})

    skip_gpu = bool(args.skip_gpu)
    skip_reason = "skip_gpu" if skip_gpu else ""
    gpu_busy_threshold = _resolve_int(args.gpu_busy_threshold, 70)
    if not skip_gpu and bool(args.skip_gpu_if_busy) and is_gpu_busy(gpu_busy_threshold):
        skip_gpu = True
        skip_reason = "gpu_busy"
        _log_event(
            event_log,
            {
                "event": "todo_gpu_skipped_busy",
                "run_id": run_id,
                "threshold": gpu_busy_threshold,
            },
        )

    pending = [task for task in tasks if task.enabled]
    blocked = {
        issue.task_id: issue.message
        for issue in issues
        if issue.level == "error"
    }
    running: List[RunningTask] = []
    failures = 0

    while pending or running:
        completed: List[RunningTask] = []
        for record in list(running):
            if record.process.poll() is not None:
                completed.append(record)
        for record in completed:
            running.remove(record)
            status = "completed" if record.process.returncode == 0 else "failed"
            if status == "failed":
                failures += 1
            _log_event(
                event_log,
                {
                    "event": "task_end",
                    "run_id": run_id,
                    "task_id": record.spec.task_id,
                    "label": record.spec.label,
                    "status": status,
                    "return_code": record.process.returncode,
                    "log_path": str(record.log_path),
                },
            )
            print(
                f"[Todo] {record.spec.task_id} {status} (rc={record.process.returncode})."
            )

        if stop_on_error and failures:
            if running:
                time.sleep(1.0)
                continue
            break

        gpu_running = sum(1 for record in running if record.spec.requires_gpu)
        cpu_running = len(running) - gpu_running
        started_any = False

        for task in list(pending):
            if task.task_id in blocked:
                pending.remove(task)
                _log_event(
                    event_log,
                    {
                        "event": "task_skipped",
                        "run_id": run_id,
                        "task_id": task.task_id,
                        "label": task.label,
                        "reason": f"invalid_task: {blocked[task.task_id]}",
                    },
                )
                print(f"[Todo] Skipped invalid task: {task.task_id}")
                continue
            if skip_gpu and task.requires_gpu:
                pending.remove(task)
                _log_event(
                    event_log,
                    {
                        "event": "task_skipped",
                        "run_id": run_id,
                        "task_id": task.task_id,
                        "label": task.label,
                        "reason": skip_reason or "skip_gpu",
                    },
                )
                print(f"[Todo] Skipped GPU task: {task.task_id}")
                continue
            if not task.allow_parallel and running:
                continue
            if task.requires_gpu and gpu_running >= max_gpu_parallel:
                continue
            if not task.requires_gpu and cpu_running >= max_parallel:
                continue

            record = _start_task(task, log_dir=log_dir, run_id=run_id)
            running.append(record)
            pending.remove(task)
            started_any = True
            if task.requires_gpu:
                gpu_running += 1
            else:
                cpu_running += 1
            _log_event(
                event_log,
                {
                    "event": "task_start",
                    "run_id": run_id,
                    "task_id": task.task_id,
                    "label": task.label,
                    "command": task.command,
                    "log_path": str(record.log_path),
                },
            )
            print(f"[Todo] Started {task.task_id} ({task.label}).")

        if not running and not pending:
            break
        if not started_any:
            time.sleep(1.0)

    status = "completed" if failures == 0 else "failed"
    _log_event(
        event_log,
        {"event": "todo_end", "run_id": run_id, "status": status, "failures": failures},
    )
    print(f"[Todo] Run {status}. failures={failures}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
