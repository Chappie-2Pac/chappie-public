from __future__ import annotations

import builtins
from types import SimpleNamespace

import pytest

import interfaces.assistant_cli as assistant_cli_module
import interfaces.cli as cli_module
from interfaces.cli import ChappieCLI, MENU_ACTION_METHODS, MENU_SHORTCUT_METHODS


class _TTY:
    def isatty(self) -> bool:
        return True


class _NonTTY:
    def isatty(self) -> bool:
        return False


def _bare_cli() -> ChappieCLI:
    cli = object.__new__(ChappieCLI)
    cli.interface_manager = None
    cli.settings = {"language": "en", "llm_front_enabled": False}
    cli._shutdown_requested = False
    cli.last_error = None
    cli._completed_task_ids = set()
    cli._pipeline_step_averages = {}
    cli._pipeline_step_averages_at = 0.0
    cli._pipeline_step_averages_ttl = 30.0
    cli.core = SimpleNamespace(
        config=SimpleNamespace(
            llm=SimpleNamespace(provider="none", device="cpu"),
        ),
        memory_manager=SimpleNamespace(shutdown=lambda: {}),
        lifecycle=SimpleNamespace(execution_count=0),
        shutdown=lambda: None,
    )
    return cli


def test_every_help_shortcut_dispatches_to_its_declared_action(monkeypatch: pytest.MonkeyPatch) -> None:
    for letter, method_name in MENU_SHORTCUT_METHODS.items():
        cli = _bare_cli()
        called: list[str] = []
        monkeypatch.setattr(cli, method_name, lambda name=method_name: called.append(name))

        assert cli._handle_menu_shortcut(letter) is True, letter
        assert called == [method_name], letter


@pytest.mark.parametrize(
    ("command", "method_name"),
    [
        ("settings", "_run_settings_menu"),
        ("analyze", "_run_analyze_prompt"),
        ("workflow", "_run_workflow_shortcut"),
        ("pipeline", "_run_pipeline_shortcut"),
        ("memory", "_run_memory_shortcut"),
        ("artifacts", "_run_artifacts_shortcut"),
        ("builder", "_run_builder_shortcut"),
        ("docs", "_run_docs_shortcut"),
        ("hub", "_run_hub_server"),
        ("hub-client", "_run_hub_client"),
        ("hub-pair", "_run_hub_pair"),
        ("training-eval", "_run_training_eval"),
        ("pipeline-builder", "_run_pipeline_builder"),
        ("workflow-builder", "_run_workflow_builder"),
        ("connectors", "_run_connectors"),
        ("todo-check", "_run_todo_check"),
        ("todo-list", "_run_todo_list"),
        ("todo", "_run_todo"),
        ("workflow-list", "_run_workflow_registry"),
        ("pipe-verify", "_run_pipebuilder_verifier"),
        ("kb", "_run_kb_refresh"),
        ("tasks", "_handle_task_command"),
        ("preset demo", "_run_preset"),
        ("continue", "_run_continue"),
        ("boost demo", "_run_boost"),
        ("mistral-copilot", "_run_mistral_assist"),
        ("llm", "_run_llm_front"),
        ("assistant", "_run_assistant_wizard"),
        ("menu", "_show_main_menu"),
        ("start", "_run_start_menu"),
        ("harvest", "_run_harvest_wizard"),
        ("short-commands", "_show_short_commands"),
        ("skip_step", "_skip_current_pipeline_step"),
        ("sync", "_run_sync_after_run"),
        ("onboard", "_run_onboarding"),
    ],
)
def test_direct_command_alias_dispatch_is_not_swallowed(
    monkeypatch: pytest.MonkeyPatch, command: str, method_name: str
) -> None:
    cli = _bare_cli()
    called: list[tuple[str, tuple[object, ...]]] = []

    def fake(*args: object) -> None:
        called.append((method_name, args))

    monkeypatch.setattr(cli, method_name, fake)

    assert cli._handle_command(command) is True
    assert called and called[0][0] == method_name


def test_top_level_q_is_a_quit_alias_and_does_not_trigger_auto_boost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    cli.settings["auto_boost"] = True
    called: list[str] = []
    monkeypatch.setattr(cli, "_request_shutdown", lambda: called.append("quit") or False)
    monkeypatch.setattr(cli, "_run_auto_boost", lambda _prompt: (_ for _ in ()).throw(AssertionError("q must not boost")))

    assert cli._handle_command("q") is True
    assert called == ["quit"]


def test_all_start_menu_actions_have_a_safe_non_tty_smoke(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Run each real action through its non-interactive safety branch.

    Every external process/task boundary is replaced with a recorder.  This
    is intentionally different from the dispatch-only matrix: the action
    bodies themselves must return without consuming input or touching the
    host.
    """

    cli = _bare_cli()
    monkeypatch.setattr(cli_module.sys, "stdin", _NonTTY())
    monkeypatch.setattr(cli, "_print_status_bar", lambda *_args: None)
    monkeypatch.setattr(cli, "_spawn_run_chappie", lambda *_args: 0)
    monkeypatch.setattr(cli, "_spawn_run_chappie_async", lambda *_args: None)
    monkeypatch.setattr(cli, "_run_background_task", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_run_preset", lambda *_args: None)
    monkeypatch.setattr(cli, "_run_shutdown_sequence", lambda: None)
    monkeypatch.setattr(
        cli_module.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0),
    )
    monkeypatch.setattr(assistant_cli_module, "run_assistant", lambda *args, **kwargs: None)
    monkeypatch.setattr(assistant_cli_module, "run_harvest_wizard", lambda *args, **kwargs: None)

    for action, method_name in MENU_ACTION_METHODS.items():
        cli._shutdown_requested = False
        method = getattr(cli, method_name)
        method()


def test_menu_dispatch_converts_eof_from_every_real_action_to_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(builtins, "input", lambda _prompt: (_ for _ in ()).throw(EOFError))
    monkeypatch.setattr(cli, "_print_status_bar", lambda *_args: None)
    monkeypatch.setattr(cli, "_spawn_run_chappie", lambda *_args: 0)
    monkeypatch.setattr(cli, "_spawn_run_chappie_async", lambda *_args: None)
    monkeypatch.setattr(cli, "_run_background_task", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cli, "_run_preset", lambda *_args: None)
    monkeypatch.setattr(cli, "_run_shutdown_sequence", lambda: None)
    monkeypatch.setattr(cli_module.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0))
    monkeypatch.setattr(assistant_cli_module, "run_assistant", lambda *args, **kwargs: None)
    monkeypatch.setattr(assistant_cli_module, "run_harvest_wizard", lambda *args, **kwargs: None)

    for action in MENU_ACTION_METHODS:
        cli._shutdown_requested = False
        assert cli._dispatch_menu_action(action) in {None, "shutdown"}, action


def test_short_command_dispatch_matrix_builds_the_expected_pipeline_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    captured: list[tuple[list[str], str]] = []
    monkeypatch.setattr(
        cli,
        "_spawn_run_chappie_async",
        lambda args, label: captured.append((list(args), label)),
    )
    monkeypatch.setattr(cli, "_spawn_run_chappie", lambda args: captured.append((list(args), "status")))
    monkeypatch.setattr(cli, "_print_task_list", lambda: captured.append(([], "tasks")))
    monkeypatch.setattr(cli, "_print_pipeline_status", lambda run_id: captured.append(([run_id], "run")))

    cases = [
        ("/scan /tmp/source --lite", "scan", "lite"),
        ("/verify /tmp/source", "verify", "full"),
        ("/transcribe /tmp/source --full", "transcribe", "full"),
        ("/teach /tmp/source --lite --quality --curriculum", "teach", "lite"),
        ("/train /tmp/source --engine stub --lite", "train", "lite"),
    ]
    for command, label, mode in cases:
        assert cli._handle_command(command) is True
        args, actual_label = captured[-1]
        assert actual_label.startswith(f"{label}:")
        assert "--pipeline-source" in args
        assert f"--pipeline-{mode}" in args
        assert "--pipeline-stop-after" in args

    assert cli._handle_command("/status") is True
    assert captured[-1][1] == "tasks"
    assert cli._handle_command("/status --run-id run-1") is True
    assert captured[-1] == (["run-1"], "run")


def test_nested_keyboard_interrupt_is_local_to_the_parent_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()

    def interrupt() -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_run_settings_menu", interrupt)

    assert cli._handle_command("settings") is True
    assert cli._shutdown_requested is False


def test_resume_prompt_eof_is_treated_as_decline(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli_module, "get_resume_entry", lambda: {"pending": True})
    monkeypatch.setattr(builtins, "input", lambda _prompt: (_ for _ in ()).throw(EOFError))

    cli._offer_resume()


def test_memory_q_is_back_not_an_empty_query(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli, "_spawn_run_chappie", lambda args: calls.append(list(args)))
    monkeypatch.setattr(builtins, "input", lambda _prompt: "q")

    cli._run_memory_shortcut()

    assert calls == []


def test_invalid_pipeline_mode_does_not_silently_start_lite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli, "_spawn_run_chappie_async", lambda args, _label: calls.append(list(args)))
    monkeypatch.setattr(cli_module, "get_pipeline_presets", lambda _settings: {})
    answers = iter(["n", "/tmp/source", "demo task", "not-a-mode"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))

    cli._run_pipeline_shortcut()

    assert calls == []


def test_pipeline_shortcut_builds_full_command_without_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    captured: list[tuple[list[str], str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli_module, "get_pipeline_presets", lambda _settings: {})
    monkeypatch.setattr(
        cli,
        "_spawn_run_chappie_async",
        lambda args, label: captured.append((list(args), label)),
    )
    answers = iter(["n", "/tmp/source", "demo task", "full"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))

    cli._run_pipeline_shortcut()

    args, label = captured[0]
    assert label.startswith("pipeline:")
    assert args[args.index("--pipeline-source") + 1] == "/tmp/source"
    assert args[args.index("--pipeline-task") + 1] == "demo task"
    assert "--pipeline-full" in args
    assert "--pipeline-lite" not in args
    assert "--pipeline-auto-verify" in args


def test_pipeline_shortcut_can_delegate_to_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    called: list[str] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(builtins, "input", lambda _prompt: "y")
    monkeypatch.setattr(cli, "_run_pipeline_builder", lambda: called.append("builder"))

    cli._run_pipeline_shortcut()

    assert called == ["builder"]


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        ("", ["--mode", "memory-stats"]),
        ("1", ["--mode", "memory-stats"]),
        ("2", ["--mode", "memory-query", "--memory-text", "hello"]),
        ("q", []),
        ("invalid", []),
    ],
)
def test_memory_shortcut_choices_are_safe(
    monkeypatch: pytest.MonkeyPatch,
    choice: str,
    expected: list[str],
) -> None:
    cli = _bare_cli()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    answers = iter([choice] + (["hello"] if choice == "2" else []))
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    monkeypatch.setattr(cli, "_spawn_run_chappie", lambda args: calls.append(list(args)))

    cli._run_memory_shortcut()

    assert calls == ([expected] if expected else [])


@pytest.mark.parametrize("choice", ["b", "background"])
def test_todo_background_choices_start_only_the_background_task(
    monkeypatch: pytest.MonkeyPatch, choice: str
) -> None:
    cli = _bare_cli()
    background: list[tuple[object, ...]] = []
    foreground: list[tuple[object, ...]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(builtins, "input", lambda _prompt: choice)
    monkeypatch.setattr(cli, "_run_background_task", lambda *args: background.append(args))
    monkeypatch.setattr(cli_module.subprocess, "run", lambda *args, **kwargs: foreground.append(args))

    cli._run_todo()

    assert len(background) == 1
    assert foreground == []


def test_todo_foreground_and_list_choices_dispatch_correctly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    foreground: list[tuple[object, ...]] = []
    listed: list[str] = []
    monkeypatch.setattr(cli_module.subprocess, "run", lambda *args, **kwargs: foreground.append(args))
    monkeypatch.setattr(cli, "_run_todo_list", lambda: listed.append("list"))

    monkeypatch.setattr(builtins, "input", lambda _prompt: "f")
    cli._run_todo()
    assert len(foreground) == 1

    monkeypatch.setattr(builtins, "input", lambda _prompt: "l")
    cli._run_todo()
    assert listed == ["list"]


def test_hub_pair_request_builds_only_explicit_local_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    commands: list[list[str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    answers = iter(["1", "device-1", "test device", "/tmp/request.json", "y", "q"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    monkeypatch.setattr(cli, "_run_interactive_subprocess", lambda command, _label: commands.append(list(command)))

    cli._run_hub_pair()

    assert len(commands) == 1
    command = commands[0]
    assert command[command.index("--action") + 1] == "request"
    assert command[command.index("--device-id") + 1] == "device-1"
    assert command[command.index("--label") + 1] == "test device"
    assert command[command.index("--output") + 1] == "/tmp/request.json"
    assert "--lock-to-hub" in command


def test_hub_pair_import_requires_a_certificate_and_maps_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    commands: list[list[str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    answers = iter(["3", "", "n", "n", "n", "3", "cert.pem", "y", "n", "yes", "q"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    monkeypatch.setattr(cli, "_run_interactive_subprocess", lambda command, _label: commands.append(list(command)))

    cli._run_hub_pair()

    assert len(commands) == 1
    command = commands[0]
    assert command[command.index("--action") + 1] == "import"
    assert command[command.index("--cert") + 1] == "cert.pem"
    assert "--apply-host" in command
    assert "--apply-port" not in command
    assert "--import-ca" in command


def test_doc_browser_visits_a_local_file_and_returns(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    cli = _bare_cli()
    help_dir = tmp_path / "help"
    help_dir.mkdir()
    (help_dir / "local.md").write_text("local content\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    answers = iter(["1", "q"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))

    cli._run_doc_browser()


def test_venv_tool_decline_does_not_spawn_or_create(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    cli = _bare_cli()
    calls: list[tuple[object, ...]] = []
    target = tmp_path / "new-venv"
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    answers = iter([str(target), "n"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    monkeypatch.setattr(cli_module.subprocess, "run", lambda *args, **kwargs: calls.append(args))

    cli._run_venv_tool()

    assert calls == []
    assert not target.exists()


def test_docker_tool_checks_version_but_respects_declined_ps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli_module.shutil, "which", lambda _name: "/usr/bin/docker")
    monkeypatch.setattr(
        cli_module.subprocess,
        "run",
        lambda args, **kwargs: calls.append(list(args)),
    )
    monkeypatch.setattr(builtins, "input", lambda _prompt: "n")

    cli._run_docker_tool()

    assert calls == [["docker", "--version"]]


def test_skip_current_pipeline_step_writes_only_the_local_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    cli = _bare_cli()
    workspace = tmp_path / "storage" / "pipelines" / "run-1"
    workspace.mkdir(parents=True)
    (workspace / "pipeline_status.json").write_text(
        '{"run_id":"run-1","state":"running","current_step":"chunk"}',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    cli._skip_current_pipeline_step()

    payload = (workspace / "pipeline_skip.json").read_text(encoding="utf-8")
    assert '"run_id": "run-1"' in payload
    assert '"step": "chunk"' in payload


def test_task_subcommands_dispatch_to_the_matching_action(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    calls: list[tuple[str, tuple[object, ...]]] = []
    for name in ("_show_task_log", "_follow_task_log", "_print_task_info", "_attach_task", "_send_task_input", "_stop_task", "_print_task_list"):
        monkeypatch.setattr(cli, name, lambda *args, _name=name: calls.append((_name, args)))

    for command in (
        "tasks",
        "task list",
        "task log abc",
        "task tail abc",
        "task follow abc",
        "task info abc",
        "task show abc",
        "task attach abc",
        "task send abc hello world",
        "task input abc hello world",
        "task stop abc",
        "task kill abc",
    ):
        cli._handle_task_command(command)

    names = [name for name, _args in calls]
    assert names.count("_print_task_list") == 2
    assert names.count("_show_task_log") == 2
    assert names.count("_follow_task_log") == 1
    assert names.count("_print_task_info") == 2
    assert names.count("_attach_task") == 1
    assert names.count("_send_task_input") == 2
    assert names.count("_stop_task") == 2


def test_task_subcommands_are_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    calls: list[str] = []
    monkeypatch.setattr(cli, "_show_task_log", lambda task_id: calls.append(task_id))
    monkeypatch.setattr(cli, "_print_task_list", lambda: None)

    cli._handle_task_command("TASK LOG abc")

    assert calls == ["abc"]


def test_capability_settings_ignore_corrupt_persisted_numbers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    pending = {
        "language": "en",
        "llm_front_tool_max_calls": "not-a-number",
        "llm_front_history_limit": "broken",
    }
    answers = iter(["5"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))

    cli._run_capability_settings(pending)

    assert pending["llm_front_tool_max_calls"] == "not-a-number"
    assert pending["llm_front_history_limit"] == "broken"


def test_corrupt_pipeline_status_does_not_break_task_eta(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(
        cli,
        "_load_pipeline_status",
        lambda _run_id: {
            "steps_requested": ["chunk"],
            "current_step": "chunk",
            "current_step_index": "not-an-integer",
        },
    )
    monkeypatch.setattr(cli, "_load_pipeline_step_averages", lambda: {"chunk": 10.0})

    assert cli._estimate_pipeline_eta("run-1") == 10
    assert cli._format_pipeline_progress(
        {
            "steps_requested": ["chunk"],
            "current_step": "chunk",
            "current_step_index": "not-an-integer",
        }
    ) == "chunk"


def test_continue_uses_project_absolute_path_outside_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    cli = _bare_cli()
    calls: list[list[str]] = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        cli_module.subprocess,
        "run",
        lambda command, check=False: calls.append(command),
    )

    cli._run_continue()

    assert calls == [[
        cli_module.sys.executable,
        str(cli_module.PROJECT_ROOT / "scripts" / "run_chappie_continue.py"),
    ]]


def test_cli_run_returns_completed_on_eof_and_130_on_top_level_ctrl_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(cli, "_print_banner", lambda: None)
    monkeypatch.setattr(cli, "_offer_resume", lambda: None)
    monkeypatch.setattr(cli_module.sys, "stdin", _NonTTY())
    monkeypatch.setattr(cli, "_read_input", lambda: None)
    assert cli.run() == "completed"

    cli = _bare_cli()
    monkeypatch.setattr(cli, "_print_banner", lambda: None)
    monkeypatch.setattr(cli, "_offer_resume", lambda: None)
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli, "_read_input", lambda: (_ for _ in ()).throw(KeyboardInterrupt))
    monkeypatch.setattr(cli, "_handle_interrupt", lambda: False)
    assert cli.run() == "user_interrupt"


def test_todo_invalid_choice_does_not_start_a_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cli = _bare_cli()
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(cli_module.subprocess, "run", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(builtins, "input", lambda _prompt: "not-a-choice")

    cli._run_todo()

    assert calls == []


def test_mistral_ctrl_c_returns_to_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    cli.core.config.llm.provider = "transformers"
    cli._get_primary_llm = lambda: SimpleNamespace(generate=lambda *_args, **_kwargs: "ok")
    monkeypatch.setattr(cli_module.sys, "stdin", _TTY())
    monkeypatch.setattr(builtins, "input", lambda _prompt: (_ for _ in ()).throw(KeyboardInterrupt))

    assert cli._run_mistral_assist() is False


def test_llm_front_ctrl_c_returns_to_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    cli.settings["llm_front_enabled"] = True
    cli._get_primary_llm = lambda: SimpleNamespace()

    class _Session:
        def __init__(self, *args, **kwargs):
            pass

        def run(self) -> str:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli_module, "LLMFrontSession", _Session)

    assert cli._run_llm_front() == "quit"


def test_confirmation_eof_is_a_safe_decline(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    monkeypatch.setattr(builtins, "input", lambda _prompt: (_ for _ in ()).throw(EOFError))

    assert cli._confirm_simple("Continue?", default=True) is False


def test_settings_reject_unknown_search_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    pending = {"language": "en", "search_provider": "none"}
    answers = iter(["2", "bogus", "7"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    cli._run_feature_settings(pending)

    assert pending["search_provider"] == "none"


def test_settings_reject_unknown_network_and_kb_profiles(monkeypatch: pytest.MonkeyPatch) -> None:
    cli = _bare_cli()
    pending = {
        "language": "en",
        "network_policy": {},
        "network_policy_profile": "custom",
        "llm_interface_kb_profile": "docs",
    }

    answers = iter(["1", "bogus", "14"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    cli._run_network_policy_settings(pending)
    assert pending["network_policy_profile"] == "custom"

    answers = iter(["1", "bogus", "5"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    cli._run_kb_profile_settings(pending)
    assert pending["llm_interface_kb_profile"] == "docs"


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "not-a-number"])
def test_optional_float_rejects_non_finite_and_invalid_values(value: str) -> None:
    assert ChappieCLI._parse_optional_float(value) is None
