#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard_ca import (
    AccessGuardCA,
    CertRequest,
    CertStore,
    RevocationStore,
    TrustStore,
)
from chappie_core.benchmark import BenchmarkRunner
from chappie_core.error_reporting import ErrorContext, ErrorReporter
from chappie_core.lock_registry import LockRegistry, LockTimeout
from chappie_core.log_router import LogRouter
from chappie_core.pipeline_builder import PipelinePlan
from chappie_core.pipeline_preflight import PipelinePreflight
from chappie_core.recovery import RecoveryManager
from chappie_core.session_state import get_resume_entry
from chappie_core.training_adapter import list_engines


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _run_cmd(
    cmd: list[str],
    *,
    expect_failure: bool = False,
    timeout: int = 180,
) -> str:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    if expect_failure:
        _assert(proc.returncode != 0, f"Expected failure, got rc=0. Output:\n{output}")
        return output
    _assert(proc.returncode == 0, f"Command failed rc={proc.returncode}. Output:\n{output}")
    return output


def _ticket_a1_1() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        reg = LockRegistry(Path(tmp))
        handle = reg.acquire("gpu", timeout_seconds=0)
        try:
            try:
                reg.acquire("gpu", timeout_seconds=0)
                raise RuntimeError("Expected LockTimeout on second acquire.")
            except LockTimeout:
                pass
        finally:
            reg.release(handle)
        stale_path = reg._lock_path("stale")
        stale_path.write_text(json.dumps({"timestamp": time.time() - 10_000}), encoding="utf-8")
        handle = reg.acquire("stale", timeout_seconds=0, stale_seconds=1)
        reg.release(handle)
        stale_pid_path = reg._lock_path("stale_pid")
        stale_pid_path.write_text(
            json.dumps({"pid": 999_999, "timestamp": time.time()}), encoding="utf-8"
        )
        handle = reg.acquire("stale_pid", timeout_seconds=0, stale_seconds=3600)
        reg.release(handle)


def _ticket_a1_2() -> None:
    entry = get_resume_entry()
    _assert(entry is not None, "Session state missing resume entry.")
    _assert(entry.get("status") in {"completed", "failed"}, "Resume entry missing status.")
    _assert(entry.get("args"), "Resume entry missing args.")

    run_id = entry.get("run_id") or "todo_resume_check"
    workspace = Path("storage") / "pipelines" / run_id
    summary_path = workspace / "pipeline_summary.json"
    if not summary_path.exists():
        cmd = [
            sys.executable,
            "scripts/run_chappie.py",
            "--mode",
            "llm-pipeline",
            "--pipeline-lite",
            "--pipeline-run-id",
            run_id,
            "--pipeline-source",
            "example_input",
            "--pipeline-step",
            "scan",
            "--pipeline-step",
            "manifest",
            "--no-run-settings",
        ]
        _run_cmd(cmd, timeout=180)
    _assert(summary_path.exists(), f"Missing pipeline summary: {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    resume = summary.get("resume")
    _assert(isinstance(resume, dict), "Summary missing resume block.")
    _assert("requested" in resume and "auto" in resume, "Resume block missing fields.")


def _ticket_a1_3() -> None:
    cmd = [
        sys.executable,
        "scripts/run_chappie.py",
        "--mode",
        "llm-pipeline",
        "--pipeline-lite",
        "--pipeline-transcribe",
        "--pipeline-transcribe-device",
        "cpu",
        "--pipeline-source",
        "example_input",
        "--pipeline-step",
        "scan",
        "--pipeline-step",
        "manifest",
        "--no-run-settings",
    ]
    output = _run_cmd(cmd, expect_failure=True, timeout=120)
    _assert(
        "allow-cpu" in output.lower(),
        "GPU-first gate did not trigger expected allow-cpu message.",
    )


def _ticket_a2_1() -> None:
    targets = {
        "scripts/run_chappie.py": "ensure_access_guard(",
        "scripts/chappie_fetch.py": "ensure_access_guard(",
        "interfaces/assistant_cli.py": "ensure_access_guard(",
        "chappie_core/hub_server.py": "_check_access_guard",
    }
    for path, needle in targets.items():
        data = Path(path).read_text(encoding="utf-8", errors="ignore")
        _assert(needle in data, f"Access Guard hook missing in {path}.")


def _ticket_a2_2() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        ca = AccessGuardCA(
            settings={
                "access_guard_ca": {
                    "allowed_roles": ["task", "session", "service", "device"],
                    "default_scopes": ["network.*"],
                    "role_ttl_seconds": {"task": 3600},
                }
            },
            cert_store=CertStore(base / "certs.jsonl"),
            trust_store=TrustStore(base / "trust_scores.json"),
            revocation_store=RevocationStore(base / "revoked.jsonl"),
        )
        request = CertRequest(
            subject_id="todo_ticket",
            role="task",
            scopes=["network.http", "pipeline.*"],
            ttl_seconds=1200,
            purpose="todo_ticket_check",
        )
        cert, reason = ca.issue(request)
        _assert(cert is not None and not reason, f"Cert issue failed: {reason}")
        decision = ca.record_usage(cert.cert_id, {"action": "network.http", "host": "example.com"})
        _assert(decision.allowed, f"Usage denied: {decision.reason}")
        decision = ca.record_usage(cert.cert_id, {"action": "network.forbidden", "allowed": False})
        _assert(not decision.allowed, "Expected usage violation.")
        cert_after, reason = ca.verify(cert.cert_id)
        _assert(cert_after is None and reason == "cert_revoked", "Cert not revoked after violation.")


def _ticket_a2_3() -> None:
    cli = Path("interfaces/cli.py").read_text(encoding="utf-8", errors="ignore")
    _assert("_run_network_policy_settings" in cli, "Network policy UI handler missing.")
    _assert("Network policy" in cli, "Network policy UI text missing.")


def _ticket_a3_1() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        log_path = Path(tmp) / "fatal.jsonl"
        reporter = ErrorReporter(log_path=log_path)
        ctx = ErrorContext(run_id="todo", mode="llm-pipeline", pipeline_step="scan")
        error_id = reporter.report_fatal("todo fatal", exc=RuntimeError("boom"), context=ctx)
        _assert(log_path.exists(), "Fatal log not written.")
        raw = log_path.read_text(encoding="utf-8")
        _assert(error_id in raw, "Fatal log missing error id.")
        recovery = RecoveryManager(state_path=Path(tmp) / "recovery_state.json", gpu_overload_limit=1)
        recovery.record_fatal(error_id=error_id, run_id="todo", step="scan", index=1, gpu_overload=True)
        state = json.loads((Path(tmp) / "recovery_state.json").read_text(encoding="utf-8"))
        _assert(state.get("last_error_id") == error_id, "Recovery state missing error id.")
        _assert(state.get("gpu_overload_count") == 1, "Recovery state missing GPU overload count.")


def _ticket_a3_2() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        log_path = Path(tmp) / "human.log"
        router = LogRouter(human_log_path=log_path)
        router.handle_event(
            {"event": "pipeline_start", "timestamp": "now", "run_id": "todo", "task": "scan"}
        )
        router.handle_event(
            {"event": "step_end", "timestamp": "now", "run_id": "todo", "step": "scan", "step_index": 1}
        )
        _assert(log_path.exists(), "Human log not created.")
        text = log_path.read_text(encoding="utf-8")
        _assert("pipeline_start" in text and "step_end" in text, "Log router output missing.")


def _ticket_a3_3() -> None:
    run_id = "todo_resume_check"
    summary_path = Path("storage") / "pipelines" / run_id / "pipeline_summary.json"
    if not summary_path.exists():
        _ticket_a1_2()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    stats = summary.get("stats") or {}
    step_durations = stats.get("step_durations") or {}
    _assert(step_durations, "Step durations missing in pipeline summary.")


def _ticket_a4_2() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        plan_path = Path(tmp) / "todo_plan.json"
        cmd = [
            sys.executable,
            "scripts/chappie_todo.py",
            "--plan",
            str(plan_path),
            "--check",
        ]
        _run_cmd(cmd, timeout=60)
        payload = json.loads(plan_path.read_text(encoding="utf-8"))
        tasks = payload.get("tasks") or []
        task_ids = {str(task.get("id") or "") for task in tasks}
        _assert("kb-refresh-docs-code" in task_ids, "KB refresh task missing in todo plan.")
        _assert("kb-verify-docs-code" in task_ids, "KB verify task missing in todo plan.")


def _ticket_a5_1() -> None:
    engines = list_engines()
    names = {engine.name: engine for engine in engines}
    _assert("stub" in names, "Training adapter missing stub engine.")
    stub = names["stub"]
    _assert(stub.script_path and stub.script_path.exists(), "Stub trainer script missing.")


def _ticket_a5_2() -> None:
    cmd = [
        sys.executable,
        "scripts/train_transformers.py",
        "--dataset",
        "storage/todo/placeholders/training_ready_units.jsonl",
        "--output-dir",
        "storage/todo/placeholders/transformers_out",
        "--dry-run",
    ]
    _run_cmd(cmd, timeout=120)


def _ticket_a5_3() -> None:
    cmd = [
        sys.executable,
        "scripts/train_nemo_stub.py",
        "--dataset",
        "storage/todo/placeholders/training_ready_units.jsonl",
        "--output-dir",
        "storage/todo/placeholders/nemo_out",
    ]
    _run_cmd(cmd, timeout=120)


def _ticket_a6_1() -> None:
    settings = {"profile": "jetson"}
    plan = PipelinePlan(name="jetson", task="test", mode="lite", args=[], features={"transcribe": True})
    preflight = PipelinePreflight(settings=settings, gpu_checker=lambda: False)
    report = preflight.run(plan)
    errors = [item for item in report.findings if item.status == "error"]
    _assert(any(item.key == "gpu.jetson" for item in errors), "Jetson GPU preflight error missing.")


def _ticket_a6_2() -> None:
    recovery = RecoveryManager(state_path=Path(tempfile.gettempdir()) / "todo_recovery.json")
    recovery.state.gpu_overload_count = 1
    runner = BenchmarkRunner(recovery_state=recovery.state)
    rec = runner.recommend_for_step("transcribe")
    _assert("transcribe_max_chars" in rec.overrides, "Benchmark override missing for transcribe.")
    rec = runner.recommend_for_step("teach")
    _assert("teach_llm_threads" in rec.overrides, "Benchmark override missing for teach.")


def _ticket_a7_1() -> None:
    cli = Path("interfaces/cli.py").read_text(encoding="utf-8", errors="ignore")
    _assert("render_start_menu" in cli, "Start menu renderer not wired in CLI.")
    _assert(Path("interfaces/start_menu.py").exists(), "Start menu module missing.")


def _ticket_a7_2() -> None:
    _assert(Path("interfaces/layers/sidebar.py").exists(), "Sidebar layer missing.")
    _assert(Path("interfaces/layers/status_bar.py").exists(), "Status bar layer missing.")


def _ticket_a7_3() -> None:
    cli = Path("interfaces/cli.py").read_text(encoding="utf-8", errors="ignore")
    _assert("_handle_task_command" in cli, "Task input router missing in CLI.")
    _assert("task_manager" in cli, "Task manager not referenced in CLI.")


TICKETS: Dict[str, Callable[[], None]] = {
    "a1-1-idempotency-locks": _ticket_a1_1,
    "a1-2-resume-summary": _ticket_a1_2,
    "a1-3-gpu-first-gate": _ticket_a1_3,
    "a2-1-access-guard-coverage": _ticket_a2_1,
    "a2-2-ag-ca-hub": _ticket_a2_2,
    "a2-3-network-policy-ui": _ticket_a2_3,
    "a3-1-fatal-error-policy": _ticket_a3_1,
    "a3-2-log-harmonize": _ticket_a3_2,
    "a3-3-step-snapshots": _ticket_a3_3,
    "a4-2-kb-refresh-task": _ticket_a4_2,
    "a5-1-training-adapter": _ticket_a5_1,
    "a5-2-train-transformers-backend": _ticket_a5_2,
    "a5-3-train-nemo-stub": _ticket_a5_3,
    "a6-1-jetson-gpu-preflight": _ticket_a6_1,
    "a6-2-jetson-benchmark": _ticket_a6_2,
    "a7-1-start-menu-main": _ticket_a7_1,
    "a7-2-sidebar-statusbar": _ticket_a7_2,
    "a7-3-input-router": _ticket_a7_3,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a todo ticket check")
    parser.add_argument("--ticket", required=True, help="Ticket id (e.g. a1-1-idempotency-locks)")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    ticket = args.ticket.strip()
    handler = TICKETS.get(ticket)
    if not handler:
        raise SystemExit(f"Unknown ticket: {ticket}")
    handler()
    print(f"[TodoTicket] {ticket}: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
