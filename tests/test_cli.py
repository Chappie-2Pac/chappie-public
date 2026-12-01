from __future__ import annotations

import builtins
from types import SimpleNamespace

import pytest

import interfaces.cli as cli_module
from interfaces.cli import ChappieCLI
from interfaces.start_menu import build_start_menu, render_start_menu


class _TTY:
    def isatty(self) -> bool:
        return True


def _bare_cli() -> ChappieCLI:
    cli = object.__new__(ChappieCLI)
    cli.interface_manager = None
    cli.settings = {"language": "en"}
    cli._shutdown_requested = False
    cli.last_error = None
    return cli


def test_start_menu_exit_propagates_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    item = SimpleNamespace(children=[], action="exit")

    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(
        cli_module,
        "render_start_menu",
        lambda *args, **kwargs: ("menu", {"1": item}),
    )
    monkeypatch.setattr(builtins, "input", lambda prompt: "1")

    def request_shutdown() -> bool:
        cli._shutdown_requested = True
        return True

    monkeypatch.setattr(cli, "_request_shutdown", request_shutdown)

    assert cli._handle_command("start") == "shutdown"


def test_start_menu_eof_returns_without_fatal_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(
        cli_module,
        "render_start_menu",
        lambda *args, **kwargs: ("menu", {}),
    )

    def eof(prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr(builtins, "input", eof)

    assert cli._run_start_menu() is None
    assert cli.last_error is None


def test_nested_command_eof_is_handled_as_submenu_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    def eof() -> None:
        raise EOFError

    monkeypatch.setattr(cli, "_run_settings_menu", eof)

    assert cli._handle_command("settings") is True


def test_system_menu_shortcuts_match_global_shortcuts() -> None:
    root = build_start_menu()
    system = next(item for item in root.children if item.title["en"] == "System")
    rendered, mapping = render_start_menu("en", node=system, show_navigation=True)

    assert "Chappie Hub Server (V)" in rendered
    assert "Chappie Hub Client (V)" not in rendered
    assert mapping["v"].action == "hub"


@pytest.mark.parametrize(
    ("letter", "method_name"),
    [
        ("Y", "_run_pipeline_builder"),
        ("W", "_run_workflow_builder"),
        ("U", "_run_training_eval"),
        ("V", "_run_hub_server"),
    ],
)
def test_help_advertised_menu_shortcuts_dispatch(
    monkeypatch: pytest.MonkeyPatch,
    letter: str,
    method_name: str,
) -> None:
    cli = _bare_cli()
    called: list[str] = []
    monkeypatch.setattr(cli, method_name, lambda: called.append(method_name))

    assert cli._handle_menu_shortcut(letter) is True
    assert called == [method_name]
