#!/usr/bin/env python3
"""
Sidecar viewer for the Chappie sidebar state file.
Run in a second terminal (or with --gui) to get a dedicated status monitor.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.settings_store import load_settings


ANSI_CLEAR = "\033[2J\033[H"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

LAVA_FRAMES = [
    [
        "   .   o   .   ",
        "  ooo  ..  o  ",
        "   .. ooo  .  ",
        " o   .   o   ",
        "  . o  ..  . ",
        "    o   .    ",
    ],
    [
        "  o   .   o  ",
        "   .. ooo .. ",
        "  ooo  ..  o ",
        " .   o   .  ",
        "  o  ..  o  ",
        "   .   o    ",
    ],
    [
        "   o   .   o ",
        "  .. ooo  .. ",
        " ooo  ..  o ",
        "  .  o   . ",
        " .  .. o   ",
        "   o   .   ",
    ],
]


def parse_args() -> argparse.Namespace:
    settings = load_settings()
    parser = argparse.ArgumentParser(description="Render the Chappie sidebar sidecar.")
    parser.add_argument(
        "--state",
        default=settings.get("ui_sidebar_state_path", "storage/ui/sidebar_state.json"),
        help="Sidebar state path (JSON)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=float(settings.get("ui_sidebar_refresh_seconds", 2.0) or 2.0),
        help="Refresh interval in seconds",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=0,
        help="Render width (0 = auto)",
    )
    parser.add_argument(
        "--no-border",
        action="store_true",
        help="Disable the ASCII frame border",
    )
    parser.add_argument(
        "--no-lava",
        action="store_true",
        help="Disable local lava animation",
    )
    parser.add_argument(
        "--no-header",
        action="store_true",
        help="Disable the header line",
    )
    parser.add_argument(
        "--title",
        help="Override header title (still shows timestamp unless --no-header)",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=0,
        help="Limit output to N lines (0 = no limit)",
    )
    parser.add_argument(
        "--watch-pane",
        help="Internal tmux pane target to watch; exit when it disappears",
    )
    parser.add_argument(
        "--cleanup-session",
        help="Internal tmux session target to terminate when --watch-pane exits",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Render in a Tkinter window instead of the terminal",
    )
    return parser.parse_args()


def _strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def _read_state(path: Path) -> Tuple[List[str], str]:
    if not path.exists():
        return (["Waiting for sidebar state...", f"Path: {path}"], "missing")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return (["Sidebar state unreadable.", f"Path: {path}"], "invalid")
    lines = payload.get("lines") or []
    timestamp = payload.get("timestamp") or "-"
    if not lines:
        return (["Sidebar state empty.", f"Path: {path}"], "empty")
    return ([str(line) for line in lines], str(timestamp))


def _fit_line(text: str, width: int) -> str:
    if width <= 0:
        return text
    raw = _strip_ansi(text)
    if len(raw) <= width:
        return raw.ljust(width)
    return raw[: max(0, width - 3)].rstrip() + "..."


def _apply_lava(lines: List[str], frame_index: int) -> List[str]:
    stripped = [_strip_ansi(line).strip() for line in lines]
    lava_idx = None
    for idx, value in enumerate(stripped):
        if value.lower() == "lava":
            lava_idx = idx
            break
    if lava_idx is None:
        return lines
    frame = LAVA_FRAMES[frame_index % len(LAVA_FRAMES)]
    result = list(lines)
    for offset, frame_line in enumerate(frame, start=1):
        target = lava_idx + offset
        if target < len(result):
            result[target] = frame_line
        else:
            result.append(frame_line)
    return result


def _build_render_lines(
    lines: List[str],
    timestamp: str,
    *,
    header: bool,
    title: str | None,
    max_lines: int,
) -> List[str]:
    if header:
        header_title = title if title else "Chappie Sidebar"
        render_lines = [f"{header_title} (updated {timestamp})"]
        if lines:
            render_lines.append("")
            render_lines.extend(lines)
    else:
        render_lines = list(lines)
    if max_lines and max_lines > 0:
        render_lines = render_lines[:max_lines]
    return render_lines


def _render(lines: List[str], width: int, *, border: bool) -> str:
    if width <= 0:
        width = shutil.get_terminal_size(fallback=(50, 24)).columns
    width = max(20, width)
    inner_width = width - 2 if border else width

    fitted = [_fit_line(line, inner_width) for line in lines]
    if not border:
        return "\n".join(fitted)

    top = "+" + "-" * inner_width + "+"
    body = [f"|{line}|" for line in fitted]
    bottom = "+" + "-" * inner_width + "+"
    return "\n".join([top] + body + [bottom])


def _render_lines(lines: List[str], width: int, *, border: bool) -> List[str]:
    if width <= 0:
        width = max([len(_strip_ansi(line)) for line in lines] or [50])
    width = max(20, width)
    inner_width = width - 2 if border else width
    fitted = [_fit_line(line, inner_width) for line in lines]
    if not border:
        return fitted
    top = "+" + "-" * inner_width + "+"
    body = [f"|{line}|" for line in fitted]
    bottom = "+" + "-" * inner_width + "+"
    return [top] + body + [bottom]


def _watched_pane_alive(target: Optional[str]) -> bool:
    """Return whether an optional tmux pane target is still running.

    The sidecar is also a standalone utility, so the watch is opt-in.  A
    failed tmux query is treated as a terminated target: keeping a sidecar
    alive after its Chappie process has gone away leaves an orphaned tmux
    session that breaks the next launch.
    """

    if not target:
        return True
    if shutil.which("tmux") is None:
        return False
    result = subprocess.run(
        [
            "tmux",
            "display-message",
            "-p",
            "-t",
            target,
            "#{pane_id}|#{pane_dead}",
        ],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if result.returncode != 0:
        return False
    pane_id, separator, pane_dead = result.stdout.strip().partition("|")
    if not separator or not pane_id:
        return False
    return pane_dead.strip().lower() not in {"1", "true", "yes"}


def _cleanup_tmux_session(target: Optional[str]) -> None:
    if not target or shutil.which("tmux") is None:
        return
    subprocess.run(
        ["tmux", "kill-session", "-t", target],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _run_terminal(
    *,
    state_path: Path,
    interval: float,
    width: int,
    border: bool,
    no_lava: bool,
    no_header: bool,
    title: str | None,
    max_lines: int,
    watch_pane: Optional[str],
    cleanup_session: Optional[str],
) -> int:
    frame_index = 0
    while True:
        if not _watched_pane_alive(watch_pane):
            _cleanup_tmux_session(cleanup_session)
            return 0
        lines, timestamp = _read_state(state_path)
        if not no_lava:
            lines = _apply_lava(lines, frame_index)
        render_lines = _build_render_lines(
            lines,
            timestamp,
            header=not no_header,
            title=title,
            max_lines=max_lines,
        )
        rendered = _render(render_lines, width, border=border)
        sys.stdout.write(ANSI_CLEAR)
        sys.stdout.write(rendered)
        sys.stdout.write("\n")
        sys.stdout.flush()
        frame_index += 1
        time.sleep(interval)


def _run_gui(
    *,
    state_path: Path,
    interval: float,
    width: int,
    border: bool,
    no_lava: bool,
    no_header: bool,
    title: str | None,
    max_lines: int,
    watch_pane: Optional[str],
    cleanup_session: Optional[str],
) -> int:
    try:
        import tkinter as tk
        import tkinter.font as tkfont
    except Exception as exc:
        sys.stderr.write(f"Tkinter is not available: {exc}\n")
        sys.stderr.write("Hint: install python3-tk or use terminal mode.\n")
        sys.stderr.write("Try: python scripts/install_system_deps.py\n")
        return 1

    root = tk.Tk()
    root.title("Chappie Sidebar")
    root.configure(bg="#f7f2e9")

    header_var = tk.StringVar(value="Chappie Sidebar")
    header = None
    if not no_header:
        header = tk.Label(
            root,
            textvariable=header_var,
            bg="#f7f2e9",
            fg="#1f7a3b",
            font=("TkDefaultFont", 11, "bold"),
            anchor="w",
            padx=10,
            pady=6,
        )
        header.pack(fill="x")

    text_font = tkfont.nametofont("TkFixedFont")
    render_width = width if width > 0 else 52
    text = tk.Text(
        root,
        wrap="none",
        height=28,
        width=render_width,
        bg="#f7f2e9",
        fg="#1b1b1b",
        font=text_font,
        padx=10,
        pady=6,
        bd=0,
        highlightthickness=0,
    )
    text.pack(fill="both", expand=True)

    frame_index = 0

    def refresh() -> None:
        nonlocal frame_index
        if not _watched_pane_alive(watch_pane):
            _cleanup_tmux_session(cleanup_session)
            root.destroy()
            return
        lines, timestamp = _read_state(state_path)
        if not no_lava:
            lines = _apply_lava(lines, frame_index)
        frame_index += 1
        render_lines = _build_render_lines(
            lines,
            timestamp,
            header=not no_header,
            title=title,
            max_lines=max_lines,
        )
        if not no_header:
            header_title = title if title else "Chappie Sidebar"
            header_var.set(f"{header_title} (updated {timestamp})")
        rendered_lines = _render_lines(render_lines, render_width, border=border)
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("1.0", "\n".join(rendered_lines))
        text.configure(state="disabled")
        root.after(int(interval * 1000), refresh)

    refresh()
    root.mainloop()
    return 0


def _resolve_state_path(raw: str) -> Path:
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate
    return (ROOT / candidate).resolve()


def main() -> int:
    args = parse_args()
    state_path = _resolve_state_path(str(args.state))
    interval = max(0.2, float(args.interval or 1.0))
    if args.gui:
        return _run_gui(
            state_path=state_path,
            interval=interval,
            width=args.width,
            border=not args.no_border,
            no_lava=args.no_lava,
            no_header=args.no_header,
            title=args.title,
            max_lines=args.max_lines,
            watch_pane=args.watch_pane,
            cleanup_session=args.cleanup_session,
        )
    return _run_terminal(
        state_path=state_path,
        interval=interval,
        width=args.width,
        border=not args.no_border,
        no_lava=args.no_lava,
        no_header=args.no_header,
        title=args.title,
        max_lines=args.max_lines,
        watch_pane=args.watch_pane,
        cleanup_session=args.cleanup_session,
    )


if __name__ == "__main__":
    raise SystemExit(main())
