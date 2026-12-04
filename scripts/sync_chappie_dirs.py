#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.config_loader import load_config
from chappie_core.recovery import CapsuleStore, CoreCapsule
from chappie_core.session_state import (
    get_resume_entry,
    record_shutdown,
    set_sync_entry,
    update_resume_status,
    update_sync_status,
)

DEFAULT_SOURCE = ROOT
DEFAULT_TARGET = ROOT.parent / "chappie"
DEFAULT_BACKUP_DIR = ROOT.parent / "chappie_backups"
RAM_CAPSULE_DIR = Path("/dev/shm/chappie_capsules")

CHAPPIE_PROCESS_TOKENS = (
    "run_chappie.py",
    "run_chappie_continue.py",
    "chappie_hub.py",
    "chappie_assistant.py",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Backup and refresh chappie from chappie-work"
    )
    parser.add_argument(
        "--source",
        default=str(DEFAULT_SOURCE),
        help="Source directory (default: chappie-work)",
    )
    parser.add_argument(
        "--target",
        default=str(DEFAULT_TARGET),
        help="Target directory to refresh (default: chappie)",
    )
    parser.add_argument(
        "--backup-dir",
        default=str(DEFAULT_BACKUP_DIR),
        help="Directory to store backups",
    )
    parser.add_argument(
        "--skip-backup",
        action="store_true",
        help="Skip backups (not recommended)",
    )
    parser.add_argument(
        "--compress",
        action="store_true",
        help="Compress backups with gzip",
    )
    parser.add_argument(
        "--cleanup-old",
        action="store_true",
        help="Delete <target>_old after successful copy",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip running Chappie process check",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print actions without changes",
    )
    parser.add_argument(
        "--emit-resume-hook",
        action="store_true",
        default=True,
        help="Mark resume entry as pending before backup (default)",
    )
    parser.add_argument(
        "--no-resume-hook",
        action="store_false",
        dest="emit_resume_hook",
        help="Do not touch resume state before backup",
    )
    parser.add_argument(
        "--resume-after",
        action="store_true",
        help="Run run_chappie_continue.py after sync if a pending resume exists",
    )
    parser.add_argument(
        "--ram-capsule",
        action="store_true",
        help="Also copy capsule into /dev/shm (RAM capsule)",
    )
    parser.add_argument(
        "--wait-for-pid",
        type=int,
        help="Wait until the given PID exits before syncing",
    )
    parser.add_argument(
        "--wait-for-resume",
        action="store_true",
        help="Wait until the resume entry is no longer pending before syncing",
    )
    parser.add_argument(
        "--wait-interval",
        type=float,
        default=10.0,
        help="Seconds between wait checks (default: 10.0)",
    )
    parser.add_argument(
        "--wait-allow-failed",
        action="store_true",
        help="Proceed even if resume status is failed",
    )
    parser.add_argument(
        "--preserve-venv",
        action="store_true",
        default=True,
        help="Move .venv from old target to new target (default)",
    )
    parser.add_argument(
        "--no-preserve-venv",
        action="store_false",
        dest="preserve_venv",
        help="Do not move .venv from old target",
    )
    return parser.parse_args()


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def _list_running_chappie() -> list[tuple[int, str]]:
    try:
        result = subprocess.run(
            ["ps", "-eo", "pid,args"],
            check=False,
            capture_output=True,
            text=True,
        )
    except Exception:
        return []
    lines = (result.stdout or "").splitlines()
    matches: list[tuple[int, str]] = []
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        if pid == os.getpid():
            continue
        cmd = parts[1]
        for token in CHAPPIE_PROCESS_TOKENS:
            if token in cmd:
                matches.append((pid, cmd))
                break
    return matches


def _dir_writable(path: Path, *, dry_run: bool) -> bool:
    if path.exists():
        return os.access(path, os.W_OK)
    parent = path.parent
    if dry_run:
        return os.access(parent, os.W_OK)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception:
        return False
    return True


def _select_backup_dir(preferred: Path, source: Path, *, dry_run: bool) -> Path:
    if _dir_writable(preferred, dry_run=dry_run):
        return preferred
    fallback = source / "storage" / "backups"
    if preferred != fallback:
        print(f"Warning: backup dir not writable ({preferred}); using {fallback}")
    if _dir_writable(fallback, dry_run=dry_run):
        return fallback
    raise PermissionError("No writable backup directory available.")


def _backup_directory(
    source: Path,
    backup_dir: Path,
    stamp: str,
    *,
    compress: bool,
    dry_run: bool,
) -> Path:
    suffix = ".tar.gz" if compress else ".tar"
    backup_path = backup_dir / f"{source.name}_{stamp}{suffix}"
    if dry_run:
        print(f"[dry-run] backup {source} -> {backup_path}")
        return backup_path
    backup_dir.mkdir(parents=True, exist_ok=True)
    mode = "w:gz" if compress else "w"
    with tarfile.open(backup_path, mode) as archive:
        archive.add(source, arcname=source.name)
    print(f"Backup created: {backup_path}")
    return backup_path


def _resolve_config_path(source: Path) -> Path | None:
    candidates = [
        source / "storage" / "config.json",
        source / "storage" / "config.yaml",
        source / "storage" / "config.yml",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _emit_capsule(source: Path, *, ram_capsule: bool, dry_run: bool) -> None:
    config_path = _resolve_config_path(source)
    if dry_run:
        print(f"[dry-run] capsule -> {source / 'storage' / 'capsules'}")
        if ram_capsule:
            print(f"[dry-run] ram capsule -> {RAM_CAPSULE_DIR}")
        return
    config = load_config(str(config_path) if config_path else None)
    capsule_store = CapsuleStore(root=source / "storage" / "capsules")
    capsule_path = capsule_store.save(CoreCapsule.from_config(config))
    print(f"Capsule saved: {capsule_path}")
    if ram_capsule:
        target_dir = RAM_CAPSULE_DIR
        if not _dir_writable(target_dir, dry_run=False):
            target_dir = source / "storage" / "capsules_ram"
            if not _dir_writable(target_dir, dry_run=False):
                print("Warning: RAM capsule skipped (no writable target).")
                return
            print(f"Warning: /dev/shm not writable, using {target_dir}")
        try:
            ram_path = target_dir / capsule_path.name
            shutil.copy2(capsule_path, ram_path)
            print(f"RAM capsule saved: {ram_path}")
        except Exception as exc:
            print(f"Warning: RAM capsule failed: {exc}")


def _emit_resume_hook(source: Path, *, dry_run: bool) -> None:
    state_path = source / "storage" / "session_state.json"
    resume_entry = get_resume_entry(path=state_path)
    if resume_entry:
        pending = bool(resume_entry.get("pending", False))
        if dry_run:
            print(f"[dry-run] resume hook: pending={pending} status=backup")
        else:
            update_resume_status(pending=pending, status="backup", path=state_path)
            print("Resume hook set: pending backup.")
    else:
        print("Note: No resume entry found; resume hook skipped.")
    if dry_run:
        print("[dry-run] record shutdown: backup_sync")
    else:
        record_shutdown(reason="backup_sync", status="pending", path=state_path)


def _emit_sync_entry(
    *,
    state_path: Path,
    source: Path,
    target: Path,
    backup_dir: Path,
    args: argparse.Namespace,
    status: str,
    dry_run: bool,
) -> None:
    entry = {
        "pending": True,
        "status": status,
        "source": str(source),
        "target": str(target),
        "backup_dir": str(backup_dir),
        "flags": {
            "compress": bool(args.compress),
            "cleanup_old": bool(args.cleanup_old),
            "preserve_venv": bool(args.preserve_venv),
            "ram_capsule": bool(args.ram_capsule),
            "resume_after": bool(args.resume_after),
        },
    }
    if dry_run:
        print(f"[dry-run] sync entry: {entry}")
    else:
        set_sync_entry(entry, path=state_path)


def _select_python(target: Path) -> Path:
    venv_python = target / ".venv" / "bin" / "python"
    if venv_python.exists():
        return venv_python
    return Path(sys.executable)


def _pid_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_for_pid(pid: int, *, interval: float) -> None:
    print(f"Waiting for PID {pid} to exit...")
    while _pid_running(pid):
        time.sleep(interval)


def _wait_for_resume(
    *,
    state_path: Path,
    interval: float,
    allow_failed: bool,
) -> bool:
    print("Waiting for resume entry to complete...")
    while True:
        entry = get_resume_entry(path=state_path)
        if not entry:
            return True
        pending = bool(entry.get("pending"))
        status = str(entry.get("status") or "").lower()
        if not pending:
            return True
        if status == "failed" and not allow_failed:
            print("Resume status is failed. Stop waiting.")
            return False
        time.sleep(interval)


def _resume_pending(path: Path) -> bool:
    entry = get_resume_entry(path=path)
    if not entry:
        return False
    return bool(entry.get("pending", False))


def _resolve_resume_state_path(source: Path, target: Path) -> Path:
    source_state = source / "storage" / "session_state.json"
    target_state = target / "storage" / "session_state.json"
    if target_state.exists() and _resume_pending(target_state):
        return target_state
    if source_state.exists() and _resume_pending(source_state):
        return source_state
    if target_state.exists():
        return target_state
    return source_state


def _copy_source(source: Path, target: Path, *, dry_run: bool) -> None:
    def _ignore(path: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        if ".venv" in names:
            ignored.add(".venv")
        if path.endswith(os.path.join("storage")):
            if "backups" in names:
                ignored.add("backups")
            if "capsules_ram" in names:
                ignored.add("capsules_ram")
        return ignored

    if dry_run:
        print(f"[dry-run] copy {source} -> {target}")
        return
    shutil.copytree(
        source,
        target,
        dirs_exist_ok=True,
        copy_function=shutil.copy2,
        symlinks=True,
        ignore=_ignore,
    )
    print(f"Copy complete: {source} -> {target}")


def main() -> int:
    args = parse_args()
    source = Path(args.source).expanduser().resolve()
    target = Path(args.target).expanduser().resolve()
    preferred_backup_dir = Path(args.backup_dir).expanduser().resolve()
    stamp = _timestamp()

    if not source.exists() or not source.is_dir():
        print(f"ERROR: source directory not found: {source}")
        return 1
    if target.exists() and not target.is_dir():
        print(f"ERROR: target is not a directory: {target}")
        return 1
    if source == target:
        print("ERROR: source and target are the same path.")
        return 1
    if _is_within(target, source) or _is_within(source, target):
        print("ERROR: source/target must not contain each other.")
        return 1
    if _is_within(preferred_backup_dir, target):
        print("ERROR: backup-dir must not be inside target.")
        return 1

    if not args.force and not args.wait_for_pid and not args.wait_for_resume:
        running = _list_running_chappie()
        if running:
            print("ERROR: running Chappie processes found:")
            for pid, cmd in running:
                print(f"- {pid}: {cmd}")
            print("Stop them first or re-run with --force.")
            return 2

    backup_dir = _select_backup_dir(preferred_backup_dir, source, dry_run=args.dry_run)
    state_path = source / "storage" / "session_state.json"
    sync_status = "waiting" if args.wait_for_pid or args.wait_for_resume else "running"
    _emit_sync_entry(
        state_path=state_path,
        source=source,
        target=target,
        backup_dir=backup_dir,
        args=args,
        status=sync_status,
        dry_run=args.dry_run,
    )

    if args.wait_for_pid:
        _wait_for_pid(args.wait_for_pid, interval=args.wait_interval)
    if args.wait_for_resume:
        resume_state_path = _resolve_resume_state_path(source, target)
        if resume_state_path != state_path:
            print(f"Waiting on resume state: {resume_state_path}")
        ok = _wait_for_resume(
            state_path=resume_state_path,
            interval=args.wait_interval,
            allow_failed=args.wait_allow_failed,
        )
        if not ok:
            if not args.dry_run:
                update_sync_status(pending=False, status="failed", path=state_path)
            return 1
    if (args.wait_for_pid or args.wait_for_resume) and not args.dry_run:
        update_sync_status(pending=True, status="running", path=state_path)

    if args.emit_resume_hook:
        _emit_capsule(source, ram_capsule=args.ram_capsule, dry_run=args.dry_run)
        _emit_resume_hook(source, dry_run=args.dry_run)

    if not args.skip_backup:
        if target.exists():
            _backup_directory(
                target,
                backup_dir,
                stamp,
                compress=args.compress,
                dry_run=args.dry_run,
            )
        _backup_directory(
            source,
            backup_dir,
            stamp,
            compress=args.compress,
            dry_run=args.dry_run,
        )
    else:
        print("Backups skipped by --skip-backup.")

    old_target = None
    if target.exists():
        old_target = target.with_name(f"{target.name}_old")
        if old_target.exists():
            old_target = target.with_name(f"{target.name}_old_{stamp}")
        if args.dry_run:
            print(f"[dry-run] rename {target} -> {old_target}")
        else:
            target.rename(old_target)
            print(f"Renamed target: {target} -> {old_target}")

    if args.dry_run:
        print(f"[dry-run] mkdir {target}")
    else:
        target.mkdir(parents=True, exist_ok=True)

    _copy_source(source, target, dry_run=args.dry_run)

    if args.preserve_venv and old_target:
        venv_source = old_target / ".venv"
        venv_target = target / ".venv"
        if venv_source.exists():
            if venv_target.exists():
                print("Note: .venv already exists in new target, skipping move.")
            elif args.dry_run:
                print(f"[dry-run] move {venv_source} -> {venv_target}")
            else:
                shutil.move(str(venv_source), str(venv_target))
                print("Moved .venv into new target.")

    if args.cleanup_old and old_target and old_target.exists():
        if args.dry_run:
            print(f"[dry-run] delete {old_target}")
        else:
            shutil.rmtree(old_target)
            print(f"Deleted old target: {old_target}")

    if args.resume_after:
        state_path = target / "storage" / "session_state.json"
        resume_entry = get_resume_entry(path=state_path)
        if not resume_entry or not resume_entry.get("pending"):
            print("Resume after sync skipped: no pending resume entry found.")
        elif args.dry_run:
            print("[dry-run] resume after sync: run run_chappie_continue.py")
        else:
            python_bin = _select_python(target)
            script = target / "scripts" / "run_chappie_continue.py"
            if not script.exists():
                print("Resume after sync failed: missing run_chappie_continue.py")
            else:
                print("Resuming after sync...")
                subprocess.run(
                    [str(python_bin), str(script)],
                    cwd=target,
                    check=False,
                )

    if not args.dry_run:
        update_sync_status(pending=False, status="completed", path=state_path)
    print("Sync complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
