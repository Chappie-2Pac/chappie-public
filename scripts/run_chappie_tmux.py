#!/usr/bin/env python3
"""
Launch Chappie in tmux with a dedicated sidebar pane.
Usage:
  python scripts/run_chappie_tmux.py -- --mode cli
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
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
    return parser.parse_args()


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
    if args.layout == "sidebar":
        chappie_cmd = _shell_join(_build_chappie_cmd(args))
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
        subprocess.run(["tmux", "attach", "-t", session], check=True)
        return 0
    chappie_cmd = _shell_join(_build_chappie_cmd(args))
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
    subprocess.run(["tmux", "attach", "-t", session], check=True)
    return 0


def main() -> int:
    args = parse_args()
    if not _check_tmux():
        return 1
    inside_tmux = bool(os.environ.get("TMUX"))
    if inside_tmux and not args.new_session:
        return _run_inside_tmux(args)
    return _run_new_session(args)


if __name__ == "__main__":
    raise SystemExit(main())
