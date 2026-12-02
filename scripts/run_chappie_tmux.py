#!/usr/bin/env python3
"""
Launch Chappie in tmux with a dedicated sidebar pane.
Usage:
  python scripts/run_chappie_tmux.py -- --mode cli
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Chappie in tmux with a sidebar viewer pane."
    )
    parser.add_argument(
        "--width",
        type=int,
        default=46,
        help="Sidecar/LLM pane width in columns",
    )
    parser.add_argument(
        "--status-height",
        type=int,
        default=10,
        help="Top status bar height in rows (tri layout only)",
    )
    parser.add_argument(
        "--layout",
        choices=["sidebar", "tri"],
        default="sidebar",
        help="Layout mode: sidebar (default) or tri (status + CLI + LLM front)",
    )
    parser.add_argument(
        "--llm-force",
        action="store_true",
        help="Force llm-front even if disabled by settings",
    )
    parser.add_argument(
        "--side",
        choices=["right", "left"],
        default="right",
        help="Which side the sidecar pane should appear on",
    )
    parser.add_argument(
        "--state",
        help="Sidebar state path (passed to both Chappie and the viewer)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        help="Sidebar refresh interval in seconds",
    )
    parser.add_argument(
        "--no-lava",
        action="store_true",
        help="Disable local lava animation",
    )
    parser.add_argument(
        "--no-border",
        action="store_true",
        help="Disable the ASCII frame border",
    )
    parser.add_argument(
        "--session",
        default="chappie",
        help="tmux session name (used when starting a new session)",
    )
    parser.add_argument(
        "--new-session",
        action="store_true",
        help="Force a new tmux session even if already inside tmux",
    )
    parser.add_argument(
        "chappie_args",
        nargs=argparse.REMAINDER,
        help="Arguments for run_chappie.py (prefix with --)",
    )
    args = parser.parse_args()
    if args.llm_force and args.layout != "tri":
        parser.error("--llm-force requires --layout tri, which provides an LLM pane")
    return args


def _shell_join(parts: List[str]) -> str:
    return " ".join(shlex.quote(part) for part in parts)


def _build_viewer_cmd(
    args: argparse.Namespace,
    *,
    watch_pane: str | None = None,
    cleanup_session: str | None = None,
) -> List[str]:
    cmd = [sys.executable, str(ROOT / "scripts" / "sidebar_viewer.py")]
    if args.state:
        cmd += ["--state", args.state]
    if args.interval:
        cmd += ["--interval", str(args.interval)]
    if args.no_lava:
        cmd.append("--no-lava")
    if args.no_border:
        cmd.append("--no-border")
    if args.width:
        viewer_width = max(20, int(args.width) - 1)
        cmd += ["--width", str(viewer_width)]
    if watch_pane:
        cmd += ["--watch-pane", watch_pane]
    if cleanup_session:
        cmd += ["--cleanup-session", cleanup_session]
    return cmd


def _build_status_cmd(
    args: argparse.Namespace,
    *,
    watch_pane: str | None = None,
    cleanup_session: str | None = None,
) -> List[str]:
    cmd = [sys.executable, str(ROOT / "scripts" / "sidebar_viewer.py")]
    if args.state:
        cmd += ["--state", args.state]
    if args.interval:
        cmd += ["--interval", str(args.interval)]
    if args.no_lava:
        cmd.append("--no-lava")
    cmd.append("--no-border")
    cmd.append("--no-header")
    if args.status_height:
        cmd += ["--max-lines", str(max(3, int(args.status_height)))]
    if watch_pane:
        cmd += ["--watch-pane", watch_pane]
    if cleanup_session:
        cmd += ["--cleanup-session", cleanup_session]
    return cmd


def _build_llm_cmd(args: argparse.Namespace) -> List[str]:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "run_chappie.py"),
        "--mode",
        "llm-front",
        "--ui-sidebar-mode",
        "off",
    ]
    if args.llm_force:
        cmd.append("--llm-front-force")
    return cmd


def _current_session_name() -> str:
    result = subprocess.run(
        ["tmux", "display-message", "-p", "#S"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    return result.stdout.decode().strip()


def _set_pane_titles(session: str, *, main_pane: str, status_pane: str, llm_pane: str) -> None:
    if not session:
        return
    subprocess.run(
        ["tmux", "set-option", "-t", session, "pane-border-status", "top"],
        check=False,
    )
    subprocess.run(
        ["tmux", "set-option", "-t", session, "pane-border-format", "#{pane_title}"],
        check=False,
    )
    subprocess.run(["tmux", "select-pane", "-t", status_pane, "-T", "Status"], check=False)
    subprocess.run(["tmux", "select-pane", "-t", main_pane, "-T", "Chappie"], check=False)
    subprocess.run(["tmux", "select-pane", "-t", llm_pane, "-T", "LLM"], check=False)


def _build_chappie_cmd(args: argparse.Namespace) -> List[str]:
    extra_args = list(args.chappie_args)
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]
    cmd = [sys.executable, str(ROOT / "scripts" / "run_chappie.py")]
    cmd += extra_args
    cmd += ["--ui-sidebar-mode", "sidecar"]
    if args.state:
        cmd += ["--ui-sidebar-state", args.state]
    if args.interval:
        cmd += ["--ui-sidebar-refresh", str(args.interval)]
    return cmd


def _requested_mode(chappie_args: List[str]) -> str | None:
    args = list(chappie_args)
    if args and args[0] == "--":
        args = args[1:]
    for index, value in enumerate(args):
        if value == "--mode" and index + 1 < len(args):
            return args[index + 1]
        if value.startswith("--mode="):
            return value.split("=", 1)[1]
    return None


def _requests_help(chappie_args: List[str]) -> bool:
    """Return whether the child dispatcher was asked to print its help."""

    return any(value in {"-h", "--help"} for value in chappie_args)


def _prepare_exit_marker(session: str) -> Path:
    """Prepare a runtime-only marker used to propagate the child exit code."""

    safe_session = re.sub(r"[^A-Za-z0-9_.-]+", "_", session).strip("._") or "chappie"
    marker = ROOT / "storage" / "tmux" / f"{safe_session}.exit"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.unlink(missing_ok=True)
    return marker


def _build_marked_chappie_cmd(
    args: argparse.Namespace, session: str
) -> tuple[str, Path]:
    marker = _prepare_exit_marker(session)
    child_args = _build_chappie_cmd(args)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        child_args.append("--non-interactive")
    child = _shell_join(child_args)
    marker_arg = shlex.quote(str(marker))
    command = (
        f"{child}; rc=$?; printf '%s\\n' \"$rc\" > {marker_arg}; exit \"$rc\""
    )
    return command, marker


def _read_exit_marker(marker: Path) -> int:
    try:
        value = int(marker.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        sys.stderr.write(f"Could not read Chappie tmux exit marker: {marker}\n")
        return 1
    return value if 0 <= value <= 255 else 1


def _finish_new_session(session: str, marker: Path) -> int:
    """Attach interactively or wait for the marked child in a non-TTY."""
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            subprocess.run(["tmux", "attach", "-t", session], check=True)
        except subprocess.CalledProcessError as exc:
            # tmux can return non-zero when the terminal is closed while the
            # child has already written its authoritative exit marker.
            if marker.exists():
                code = _read_exit_marker(marker)
                _cleanup_finished_session(session)
                return code
            sys.stderr.write(f"Could not attach to tmux session {session}: {exc}\n")
            return 1
        if marker.exists():
            code = _read_exit_marker(marker)
            _cleanup_finished_session(session)
            return code
        return 1

    print(
        f"No interactive TTY available; waiting for tmux session {session} "
        "to finish."
    )
    try:
        timeout = max(1.0, float(os.environ.get("CHAPPIE_TMUX_WAIT_TIMEOUT", "3600")))
    except ValueError:
        timeout = 3600.0
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if marker.exists():
            code = _read_exit_marker(marker)
            _cleanup_finished_session(session)
            return code
        if not _session_exists(session):
            break
        time.sleep(0.1)
    if marker.exists():
        code = _read_exit_marker(marker)
        _cleanup_finished_session(session)
        return code
    sys.stderr.write(
        f"Timed out waiting for Chappie tmux exit marker: {marker}\n"
    )
    return 1


def _check_tmux() -> bool:
    if shutil.which("tmux"):
        return True
    sys.stderr.write("tmux is not installed or not on PATH.\n")
    sys.stderr.write("Run: python scripts/install_system_deps.py\n")
    return False


def _session_exists(name: str) -> bool:
    result = subprocess.run(
        ["tmux", "has-session", "-t", name],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def _cleanup_finished_session(name: str) -> None:
    subprocess.run(
        ["tmux", "kill-session", "-t", name],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _run_direct_noninteractive(args: argparse.Namespace) -> int:
    """Preserve stdout/stderr when no terminal exists.

    A detached tmux pane is useful for a person at a terminal, but its output
    is not connected to a pipe or CI log. Non-interactive invocations should
    therefore execute the same dispatcher directly and inherit both streams.
    """

    command = _build_chappie_cmd(args)
    if "--non-interactive" not in command:
        command.append("--non-interactive")
    return subprocess.run(command, cwd=str(ROOT), check=False).returncode


def _unique_session_name(base: str) -> str:
    name = base
    counter = 1
    while _session_exists(name):
        name = f"{base}-{counter}"
        counter += 1
    return name


def _split_flags(args: argparse.Namespace) -> List[str]:
    flags = ["-h"]
    if args.side == "left":
        flags.append("-b")
    if args.width:
        flags += ["-l", str(args.width)]
    return flags


def _run_inside_tmux(args: argparse.Namespace) -> int:
    main_pane = (
        subprocess.run(
            ["tmux", "display-message", "-p", "#{pane_id}"],
            check=False,
            stdout=subprocess.PIPE,
            text=True,
        )
        .stdout.strip()
    )
    session = _current_session_name()
    if args.layout == "sidebar":
        split_cmd = ["tmux", "split-window", "-c", str(ROOT)]
        split_cmd += _split_flags(args)
        split_cmd += ["-P", "-F", "#{pane_id}"]
        split_cmd.append(
            _shell_join(
                _build_viewer_cmd(
                    args,
                    watch_pane=main_pane or None,
                    cleanup_session=session or None,
                )
            )
        )
        subprocess.run(split_cmd, check=False)
        os.chdir(ROOT)
        chappie_cmd = _build_chappie_cmd(args)
        os.execvp(chappie_cmd[0], chappie_cmd)
    pane_id = main_pane
    if pane_id:
        status_cmd = _shell_join(
            _build_status_cmd(
                args,
                watch_pane=pane_id,
                cleanup_session=session or None,
            )
        )
        status_pane = (
            subprocess.run(
                [
                    "tmux",
                    "split-window",
                    "-v",
                    "-l",
                    str(max(3, int(args.status_height))),
                    "-b",
                    "-c",
                    str(ROOT),
                    "-t",
                    pane_id,
                    "-P",
                    "-F",
                    "#{pane_id}",
                    status_cmd,
                ],
                check=False,
                stdout=subprocess.PIPE,
            )
            .stdout.decode()
            .strip()
        )
        llm_cmd = _shell_join(_build_llm_cmd(args))
        split_cmd = [
            "tmux",
            "split-window",
            "-h",
            "-c",
            str(ROOT),
            "-t",
            pane_id,
            "-P",
            "-F",
            "#{pane_id}",
        ]
        if args.width:
            split_cmd += ["-l", str(max(20, int(args.width)))]
        split_cmd.append(llm_cmd)
        llm_pane = (
            subprocess.run(
                split_cmd,
                check=False,
                stdout=subprocess.PIPE,
            )
            .stdout.decode()
            .strip()
        )
        session = _current_session_name()
        if status_pane and llm_pane and session:
            _set_pane_titles(
                session,
                main_pane=pane_id,
                status_pane=status_pane,
                llm_pane=llm_pane,
            )
        subprocess.run(["tmux", "select-pane", "-t", pane_id], check=False)
    os.chdir(ROOT)
    chappie_cmd = _build_chappie_cmd(args)
    os.execvp(chappie_cmd[0], chappie_cmd)


def _run_new_session(args: argparse.Namespace) -> int:
    session = _unique_session_name(args.session)
    if session != args.session:
        sys.stderr.write(f"Session '{args.session}' exists, using '{session}'.\n")
    chappie_cmd, exit_marker = _build_marked_chappie_cmd(args, session)
    if args.layout == "sidebar":
        main_pane = (
            subprocess.run(
                [
                    "tmux",
                    "new-session",
                    "-d",
                    "-s",
                    session,
                    "-c",
                    str(ROOT),
                    "-P",
                    "-F",
                    "#{pane_id}",
                    chappie_cmd,
                ],
                check=True,
                stdout=subprocess.PIPE,
            )
            .stdout.decode()
            .strip()
        )
        viewer_cmd = _shell_join(
            _build_viewer_cmd(
                args,
                watch_pane=main_pane or None,
                cleanup_session=session,
            )
        )
        split_cmd = ["tmux", "split-window", "-t", session, "-c", str(ROOT)]
        split_cmd += _split_flags(args)
        split_cmd.append(viewer_cmd)
        subprocess.run(split_cmd, check=True)
        subprocess.run(["tmux", "select-pane", "-t", f"{session}.0"], check=False)
        return _finish_new_session(session, exit_marker)
    main_pane = (
        subprocess.run(
            [
                "tmux",
                "new-session",
                "-d",
                "-s",
                session,
                "-c",
                str(ROOT),
                "-P",
                "-F",
                "#{pane_id}",
                chappie_cmd,
            ],
            check=True,
            stdout=subprocess.PIPE,
        )
        .stdout.decode()
        .strip()
    )
    status_cmd = _shell_join(
        _build_status_cmd(
            args,
            watch_pane=main_pane,
            cleanup_session=session,
        )
    )
    status_pane = subprocess.run(
        [
            "tmux",
            "split-window",
            "-v",
            "-l",
            str(max(3, int(args.status_height))),
            "-b",
            "-c",
            str(ROOT),
            "-t",
            main_pane,
            "-P",
            "-F",
            "#{pane_id}",
            status_cmd,
        ],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout.decode().strip()
    llm_cmd = _shell_join(_build_llm_cmd(args))
    split_cmd = [
        "tmux",
        "split-window",
        "-h",
        "-t",
        session,
        "-c",
        str(ROOT),
        "-P",
        "-F",
        "#{pane_id}",
    ]
    if args.width:
        split_cmd += ["-l", str(max(20, int(args.width)))]
    split_cmd.append(llm_cmd)
    llm_pane = subprocess.run(
        split_cmd,
        check=True,
        stdout=subprocess.PIPE,
    ).stdout.decode().strip()
    if status_pane and llm_pane:
        _set_pane_titles(
            session,
            main_pane=main_pane,
            status_pane=status_pane,
            llm_pane=llm_pane,
        )
    subprocess.run(["tmux", "select-pane", "-t", main_pane], check=False)
    return _finish_new_session(session, exit_marker)


def main() -> int:
    args = parse_args()
    inside_tmux = bool(os.environ.get("TMUX"))
    non_tty = not sys.stdin.isatty() or not sys.stdout.isatty()
    # run_chappie defaults to its interactive CLI when --mode is omitted;
    # treat that omission as interactive here so a pipe can never hang.
    requested_mode = _requested_mode(args.chappie_args) or "cli"
    if non_tty and requested_mode == "cli" and not _requests_help(args.chappie_args):
        sys.stderr.write(
            "Interactive CLI requires a TTY. Use the launcher from a terminal, "
            "or choose a non-interactive mode such as overview/workflow.\n"
        )
        return 2
    if non_tty:
        return _run_direct_noninteractive(args)
    if not _check_tmux():
        return 1
    if inside_tmux and not args.new_session:
        return _run_inside_tmux(args)
    return _run_new_session(args)


if __name__ == "__main__":
    raise SystemExit(main())
