#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.jetson_deploy import (
    DEFAULT_EXCLUDES,
    JetsonDeploySpec,
    build_deploy_plan,
    write_plan,
)
from chappie_core.settings_store import SETTINGS_PATH, load_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chappie Jetson deploy helper (rsync based)")
    parser.add_argument("--host", help="Jetson host/IP (default: settings jetson_host)")
    parser.add_argument("--user", help="Jetson SSH user (default: settings jetson_user)")
    parser.add_argument("--port", type=int, help="SSH port (default: settings jetson_port)")
    parser.add_argument(
        "--transport",
        choices=["ssh", "local"],
        help="Transport for deploy (ssh or local copy for USB)",
    )
    parser.add_argument("--source-root", help="Local source root (default: repo root)")
    parser.add_argument("--target-root", help="Remote target root (default: settings jetson_target_root)")
    parser.add_argument(
        "--mode",
        choices=["deploy", "pull-units", "pull-logs"],
        default="deploy",
        help="Deploy mode (default: deploy)",
    )
    parser.add_argument("--no-storage", dest="sync_storage", action="store_false", default=None)
    parser.add_argument("--no-llm", dest="sync_llm", action="store_false", default=None)
    parser.add_argument("--sync-models", action="store_true")
    parser.add_argument("--exclude", action="append", default=[], help="Additional rsync exclude pattern")
    parser.add_argument("--extra-rsync-arg", action="append", default=[], help="Extra rsync arg")
    parser.add_argument("--pull-units-dest", default="storage/inbox/jetson_units")
    parser.add_argument("--pull-logs-dest", default="storage/inbox/jetson_logs")
    parser.add_argument("--write-plan", help="Write plan JSON to path")
    parser.add_argument("--print-plan", action="store_true", help="Print plan to stdout")
    parser.add_argument("--execute", action="store_true", help="Execute the rsync commands")
    parser.add_argument("--dry-run", action="store_true", help="Force dry-run (default if not --execute)")
    return parser.parse_args()


def _resolve_list(value: object) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def main() -> int:
    args = parse_args()
    settings = load_settings(SETTINGS_PATH)

    transport = (args.transport or settings.get("jetson_transport") or "ssh").strip().lower()
    host = args.host or settings.get("jetson_host", "")
    user = args.user or settings.get("jetson_user", "")
    port = args.port or settings.get("jetson_port", 22)
    target_root = args.target_root or settings.get("jetson_target_root", "/home/chappie/chappie")
    source_root = Path(args.source_root or str(ROOT))

    excludes = _resolve_list(settings.get("jetson_sync_excludes")) + list(args.exclude or [])
    if not excludes:
        excludes = list(DEFAULT_EXCLUDES)
    extra_rsync_args = _resolve_list(settings.get("jetson_sync_extra_args")) + list(
        args.extra_rsync_arg or []
    )

    spec = JetsonDeploySpec(
        transport=transport,
        host=str(host),
        user=str(user),
        port=int(port),
        source_root=source_root,
        target_root=str(target_root),
        mode=args.mode,
        dry_run=bool(args.dry_run or not args.execute),
        sync_storage=bool(args.sync_storage if args.sync_storage is not None else settings.get("jetson_sync_storage", True)),
        sync_llm=bool(args.sync_llm if args.sync_llm is not None else settings.get("jetson_sync_llm", True)),
        sync_models=bool(args.sync_models or settings.get("jetson_sync_models", False)),
        excludes=excludes,
        extra_rsync_args=extra_rsync_args,
        pull_units_dest=Path(args.pull_units_dest),
        pull_logs_dest=Path(args.pull_logs_dest),
    )

    plan = build_deploy_plan(spec)

    if args.write_plan:
        write_plan(plan, Path(args.write_plan))

    if args.print_plan or not args.execute:
        print(plan.render())

    if not args.execute:
        return 0

    failures = 0
    for task in plan.tasks:
        print(f"[Deploy] {task.name} ...")
        result = subprocess.run(task.command, check=False)
        if result.returncode != 0:
            failures += 1
            print(f"[Deploy] Failed: {task.name} (rc={result.returncode})")
            break
        print(f"[Deploy] OK: {task.name}")

    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
