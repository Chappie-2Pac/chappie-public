from __future__ import annotations

import argparse
import subprocess

from scripts import run_chappie_tmux as launcher
from scripts import sidebar_viewer


def _launcher_args(**overrides):
    values = {
        "state": None,
        "interval": None,
        "no_lava": False,
        "no_border": False,
        "width": 46,
        "status_height": 10,
        "side": "right",
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def test_viewer_command_watches_main_pane_and_session() -> None:
    command = launcher._build_viewer_cmd(
        _launcher_args(),
        watch_pane="%42",
        cleanup_session="chappie-test",
    )

    assert command[-4:] == [
        "--watch-pane",
        "%42",
        "--cleanup-session",
        "chappie-test",
    ]


def test_status_command_watches_main_pane_and_session() -> None:
    command = launcher._build_status_cmd(
        _launcher_args(),
        watch_pane="chappie-test:0.0",
        cleanup_session="chappie-test",
    )

    assert "--watch-pane" in command
    assert "chappie-test:0.0" in command
    assert command[-2:] == ["--cleanup-session", "chappie-test"]


def test_watched_pane_alive_accepts_live_pane(monkeypatch) -> None:
    monkeypatch.setattr(sidebar_viewer.shutil, "which", lambda name: "/usr/bin/tmux")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, stdout="%42|0\n")

    monkeypatch.setattr(sidebar_viewer.subprocess, "run", fake_run)

    assert sidebar_viewer._watched_pane_alive("%42") is True


def test_watched_pane_alive_stops_on_missing_pane(monkeypatch) -> None:
    monkeypatch.setattr(sidebar_viewer.shutil, "which", lambda name: "/usr/bin/tmux")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 1, stdout="")

    monkeypatch.setattr(sidebar_viewer.subprocess, "run", fake_run)

    assert sidebar_viewer._watched_pane_alive("%42") is False


def test_watched_pane_alive_is_disabled_without_target(monkeypatch) -> None:
    monkeypatch.setattr(sidebar_viewer.shutil, "which", lambda name: None)

    assert sidebar_viewer._watched_pane_alive(None) is True


def test_cleanup_session_is_best_effort(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(sidebar_viewer.shutil, "which", lambda name: "/usr/bin/tmux")

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args[0], 0)

    monkeypatch.setattr(sidebar_viewer.subprocess, "run", fake_run)

    sidebar_viewer._cleanup_tmux_session("chappie-test")

    assert calls[0][0][0] == ["tmux", "kill-session", "-t", "chappie-test"]
