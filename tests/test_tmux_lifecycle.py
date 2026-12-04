from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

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


def test_tmux_main_command_propagates_child_exit_code(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    args = _launcher_args(chappie_args=["--", "--mode", "workflow"])

    command, marker = launcher._build_marked_chappie_cmd(args, "qa/session")

    assert marker.parent == tmp_path / "storage" / "tmux"
    assert "rc=$?" in command
    assert "exit \"$rc\"" in command
    marker.write_text("7\n", encoding="utf-8")
    assert launcher._read_exit_marker(marker) == 7


def test_non_tty_marked_command_disables_child_prompts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(launcher.sys.stdout, "isatty", lambda: False)
    args = _launcher_args(chappie_args=["--", "--mode", "overview"])

    command, _marker = launcher._build_marked_chappie_cmd(args, "qa-session")

    assert "--non-interactive" in command


def test_requested_mode_accepts_separate_and_equals_forms() -> None:
    assert launcher._requested_mode(["--", "--mode", "workflow"]) == "workflow"
    assert launcher._requested_mode(["--mode=overview"]) == "overview"
    assert launcher._requested_mode(["--help"]) is None


def test_help_is_allowed_without_a_tty() -> None:
    assert launcher._requests_help(["--", "--help"]) is True
    assert launcher._requests_help(["--mode", "overview"]) is False


def test_non_tty_session_wait_returns_marked_child_code(tmp_path, monkeypatch) -> None:
    marker = tmp_path / "child.exit"
    marker.write_text("3\n", encoding="utf-8")
    monkeypatch.setattr(launcher.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(launcher.sys.stdout, "isatty", lambda: False)

    assert launcher._finish_new_session("qa-session", marker) == 3


def test_non_tty_direct_runner_inherits_dispatcher_output(monkeypatch) -> None:
    args = _launcher_args(chappie_args=["--", "--mode", "overview"])
    captured = {}
    monkeypatch.setattr(launcher, "ROOT", Path("/tmp/chappie-test-root"))
    monkeypatch.setattr(
        launcher,
        "_build_chappie_cmd",
        lambda _args: ["python3", "run_chappie.py"],
    )

    def fake_run(command, **kwargs):
        captured.update(command=command, kwargs=kwargs)
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    assert launcher._run_direct_noninteractive(args) == 7
    assert captured["command"][-1] == "--non-interactive"
    assert captured["kwargs"]["cwd"] == "/tmp/chappie-test-root"


def test_llm_force_requires_tri_layout(monkeypatch) -> None:
    monkeypatch.setattr(
        launcher.sys,
        "argv",
        ["run_chappie_tmux.py", "--llm-force", "--layout", "sidebar"],
    )
    try:
        launcher.parse_args()
    except SystemExit as exc:
        assert exc.code == 2
    else:  # pragma: no cover - assertion is the test
        raise AssertionError("sidebar accepted --llm-force")
