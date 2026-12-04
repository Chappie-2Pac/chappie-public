import json
import math
import os
import shutil
import sys
import subprocess
import time
import uuid
from datetime import datetime, timezone
import select
from pathlib import Path
from typing import Any, List, Optional

from chappie_core.core import ChappieCore
from chappie_core.llm_status import inspect_llm_runtime
from chappie_core.settings_store import (
    DEFAULT_SETTINGS,
    format_language_list,
    get_pipeline_defaults,
    get_pipeline_presets,
    get_workflow_defaults,
    load_settings,
    normalize_language,
    parse_language_list,
    resolve_reasoning_max_tokens,
    resolve_reasoning_mode,
    save_settings,
)
from chappie_core.session_state import get_resume_entry, record_shutdown
from interfaces.help_content import (
    list_help_keys,
    render_help_detail,
    render_help_overview,
    render_main_menu,
    render_onboarding,
    render_status_bar,
    render_welcome,
)
from interfaces.start_menu import render_start_menu
from interfaces.llm_booster import run_booster
from interfaces.llm_factory import build_llm
from interfaces.llm_front import LLMFrontSession
from interfaces.llm_interface import LLMInterface
from interfaces.llm_tool_runner import LLMToolRunner
from interfaces.short_command_router import load_short_command_schema, parse_short_command
from chappie_core.interface_manager import InterfaceManager
from chappie_core.task_manager import TaskManager, TaskRecord


PROJECT_ROOT = Path(__file__).resolve().parents[1]


# Keep the start-menu contract declarative so tests can compare every
# reachable leaf against the actual dispatcher without duplicating a second
# private mapping in the test suite.
MENU_ACTION_METHODS = {
    "analyze": "_run_analyze_prompt",
    "workflow": "_run_workflow_shortcut",
    "pipeline": "_run_pipeline_shortcut",
    "assistant": "_run_assistant_wizard",
    "harvest": "_run_harvest_wizard",
    "builder": "_run_builder_shortcut",
    "llm_front": "_run_llm_front",
    "mistral": "_run_mistral_assist",
    "settings": "_run_settings_menu",
    "docs": "_run_docs_shortcut",
    "kb_refresh": "_run_kb_refresh",
    "memory": "_run_memory_shortcut",
    "todo": "_run_todo",
    "artifacts": "_run_artifacts_shortcut",
    "boost": "_run_boost_shortcut",
    "preset": "_run_preset_shortcut",
    "short_commands": "_show_short_commands",
    "training_eval": "_run_training_eval",
    "continue": "_run_continue",
    "terminal": "_run_terminal",
    "browser": "_run_doc_browser",
    "venv": "_run_venv_tool",
    "docker": "_run_docker_tool",
    "hub": "_run_hub_server",
    "hub_client": "_run_hub_client",
    "hub_pair": "_run_hub_pair",
    "pipeline_builder": "_run_pipeline_builder",
    "workflow_builder": "_run_workflow_builder",
    "connectors": "_run_connectors",
    "workflow_registry": "_run_workflow_registry",
    "onboarding": "_run_onboarding",
    "exit": "_request_shutdown",
}


MENU_SHORTCUT_METHODS = {
    "A": "_run_analyze_prompt",
    "B": "_run_workflow_shortcut",
    "C": "_run_pipeline_shortcut",
    "D": "_run_memory_shortcut",
    "E": "_run_artifacts_shortcut",
    "F": "_run_assistant_wizard",
    "G": "_run_builder_shortcut",
    "H": "_run_settings_menu",
    "I": "_run_mistral_assist",
    "J": "_run_docs_shortcut",
    "K": "_run_boost_shortcut",
    "L": "_run_llm_front",
    "M": "_run_mistral_assist",
    "N": "_run_kb_refresh",
    "P": "_run_preset_shortcut",
    "O": "_run_connectors",
    "R": "_run_harvest_wizard",
    "T": "_run_todo",
    "V": "_run_hub_server",
    "U": "_run_training_eval",
    "W": "_run_workflow_builder",
    "Y": "_run_pipeline_builder",
}


_CLI_SEARCH_PROVIDERS = frozenset(
    {
        "none",
        "searxng",
        "duckduckgo",
        "qbittorrent",
        "archie",
        "ftp-auto",
        "ftp",
        "veronica",
        "gopher",
    }
)
_CLI_NETWORK_POLICY_PROFILES = frozenset({"custom", "local-only", "open-web", "locked"})
_CLI_KB_PROFILES = frozenset({"docs", "code", "custom"})


class ChappieCLI:
    """
    Command Line Interface for Chappie.

    Provides a simple REPL-style interaction loop.
    """

    def __init__(self, core: ChappieCore, interface_manager: Optional[InterfaceManager] = None):
        self.core = core
        self.settings = load_settings()
        self._primary_llm: Optional[LLMInterface] = None
        self._boost_llm: Optional[LLMInterface] = None
        self.last_error: Optional[str] = None
        self._shutdown_requested: bool = False
        self.interface_manager = interface_manager
        self.task_manager = TaskManager(
            log_dir=PROJECT_ROOT / "storage" / "tasks",
            on_update=self._update_task_status,
            state_path=PROJECT_ROOT / "storage" / "tasks" / "tasks.json",
        )
        # Loaded historical tasks are not new events for this CLI session.
        # Mark them as already observed so opening the CLI does not replay a
        # potentially very large backlog of old completion messages.
        self._completed_task_ids: set[str] = {
            task.task_id
            for task in self.task_manager.list_tasks()
            if task.status != "running"
        }
        self._pipeline_step_averages: dict[str, float] = {}
        self._pipeline_step_averages_at = 0.0
        self._pipeline_step_averages_ttl = 30.0

    def run(self) -> str:
        """
        Start the interactive CLI loop.
        """
        self._print_banner()
        self._offer_resume()

        if (
            self._get_setting("llm_front_enabled")
            and self._get_setting("auto_start_llm_front")
            and sys.stdin.isatty()
        ):
            exit_reason = self._run_llm_front()
            if exit_reason == "shutdown":
                return "shutdown"
            if exit_reason == "quit":
                self._show_main_menu()
        elif self._get_setting("auto_start_mistral") and sys.stdin.isatty():
            if self._run_mistral_assist():
                return "shutdown"

        try:
            while True:
                try:
                    user_input = self._read_input()
                except KeyboardInterrupt:
                    if self._handle_interrupt():
                        continue
                    print("\nInterrupted. Exiting.")
                    return "user_interrupt"
                if user_input is None:
                    break

                action = self._handle_command(user_input)
                if action == "shutdown":
                    return "shutdown"
                if action:
                    continue
                if self._get_setting("auto_boost"):
                    if self._run_auto_boost(user_input):
                        continue

                response = self.core.execute(user_input)
                self._print_output(response)

            return "completed"

        except KeyboardInterrupt:
            if self._handle_interrupt():
                return "completed"
            print("\nInterrupted. Exiting.")
            return "user_interrupt"
        except EOFError:
            # A nested prompt may be the first consumer to observe Ctrl-D.
            # Treat it like the top-level input reader and never surface it as
            # a fatal application error.
            self._report_input_closed()
            return "completed"
        except Exception as exc:
            print(f"\nFatal error: {exc}", file=sys.stderr)
            self.last_error = str(exc)
            return "error"

    def _read_input(self) -> Optional[str]:
        """
        Read input from stdin.
        """
        try:
            prompt = str(self.settings.get("cli_prompt") or ">").strip()
            if not prompt:
                prompt = ">"
            if not prompt.endswith(" "):
                prompt = f"{prompt} "
            return input(prompt)
        except EOFError:
            return None

    def _report_input_closed(self) -> None:
        """Report an interactive EOF without treating it as an application error."""
        if self._ui_language() == "de":
            print("\nEingabe beendet; Untermenue geschlossen.")
        else:
            print("\nInput closed; submenu ended.")

    def _print_output(self, text: Any) -> None:
        """
        Print assistant output.
        """
        if not isinstance(text, dict):
            print(text)
            return

        status = text.get("status", "unknown")
        plan = text.get("plan") or {}
        steps = text.get("steps") or []
        verification = text.get("verification") or {}
        artifacts = text.get("artifacts") or []

        if self._get_setting("cli_show_summary"):
            if self._ui_language() == "de":
                print("[Chappie] Ausfuehrung abgeschlossen.")
                print(
                    f"Status: {status} | Plan-Schritte: {len(plan.get('steps', []))} | "
                    f"Zerlegte Schritte: {len(steps)} | Artefakte: {len(artifacts)}"
                )
                if verification:
                    warnings = verification.get("warnings") or []
                    errors = verification.get("errors") or []
                    print(
                        "Verifikation:",
                        f"valid={verification.get('valid', False)}",
                        f"warnings={len(warnings)}",
                        f"errors={len(errors)}",
                    )
                if artifacts:
                    print("Artefakte:")
                    for artifact in artifacts:
                        artifact_type = artifact.get("type", "unknown")
                        artifact_path = artifact.get("path", "unknown")
                        print(f"- {artifact_type}: {artifact_path}")
            else:
                print("[Chappie] Execution completed.")
                print(
                    f"Status: {status} | Plan steps: {len(plan.get('steps', []))} | "
                    f"Decomposed steps: {len(steps)} | Artifacts: {len(artifacts)}"
                )
                if verification:
                    warnings = verification.get("warnings") or []
                    errors = verification.get("errors") or []
                    print(
                        "Verification:",
                        f"valid={verification.get('valid', False)}",
                        f"warnings={len(warnings)}",
                        f"errors={len(errors)}",
                    )
                if artifacts:
                    print("Artifacts:")
                    for artifact in artifacts:
                        artifact_type = artifact.get("type", "unknown")
                        artifact_path = artifact.get("path", "unknown")
                        print(f"- {artifact_type}: {artifact_path}")

        if self._get_setting("cli_show_json"):
            print(json.dumps(text, ensure_ascii=False, indent=2, sort_keys=True))

    def _print_banner(self) -> None:
        """
        Print startup banner.
        """
        print(
            render_welcome(
                self._ui_language(),
                llm_front_enabled=self._get_setting("llm_front_enabled"),
            )
        )
        self._print_status_bar("main")

    def _status_bar_payload(self) -> dict:
        config = self.core.config
        llm_runtime = inspect_llm_runtime(config)
        return {
            "llm_provider": config.llm.provider,
            "llm_device": config.llm.device,
            "llm_runtime_state": llm_runtime["state"],
            "llm_runtime_missing": llm_runtime["missing"],
            "ui_preset": self.settings.get("ui_preset", "-"),
            "last_error": self.last_error or "-",
            "auto_boost": self.settings.get("auto_boost"),
        }

    def _print_status_bar(self, context: str) -> None:
        if self.interface_manager:
            self.interface_manager.set_status_context(context)
            self.interface_manager.update_status_payload(self._status_bar_payload())
            self.interface_manager.render_to_stdout()
            return
        print(render_status_bar(context, self._ui_language(), self._status_bar_payload()))

    def _handle_command(self, user_input: str) -> str | bool:
        """Handle one command and turn EOF from nested prompts into a no-op.

        Most menu actions are intentionally implemented as small interactive
        functions.  Keeping the EOF boundary here means a future submenu
        cannot accidentally turn Ctrl-D into the global ``Fatal error`` path.
        The public method keeps its historical return contract.
        """
        try:
            return self._handle_command_impl(user_input)
        except EOFError:
            self._report_input_closed()
            return True
        except KeyboardInterrupt:
            # Commands that open a submenu must not turn Ctrl-C into a
            # process-wide shutdown. The top-level prompt is handled by
            # ``run`` separately, so this boundary only covers nested work.
            print("\nMenu action interrupted.")
            return True

    def _handle_command_impl(self, user_input: str) -> str | bool:
        normalized = (user_input or "").strip()
        lowered = normalized.lower()
        if self.interface_manager and self.interface_manager.handle_input(normalized):
            return True
        if not normalized:
            return True
        if self._handle_short_command(normalized):
            return True
        if lowered in {"exit", "quit", "q"}:
            if self._request_shutdown():
                return "shutdown"
            return True
        if lowered in {"stop", "cancel", "halt"}:
            if self._handle_interrupt():
                return True
            if self._ui_language() == "de":
                print("Kein laufender Task zum Stoppen gefunden.")
            else:
                print("No running task found to stop.")
            return True
        if lowered in {"quit_llm", "quit-llm", "exit_llm"}:
            self._show_main_menu()
            return True
        if len(normalized) == 1 and normalized.isalpha():
            shortcut_result = self._handle_menu_shortcut(normalized.upper())
            if shortcut_result == "shutdown":
                return "shutdown"
            if shortcut_result:
                return True
        if lowered in {"help", "?"}:
            self._show_help_overview()
            return True
        if lowered.startswith("help"):
            detail_key = self._extract_help_key(normalized)
            if detail_key:
                self._show_help_detail(detail_key)
            else:
                self._show_help_overview()
            return True
        if lowered in {"settings", "setting", "prefs", "preferences", "config", "s"}:
            self._run_settings_menu()
            return True
        if lowered in {"analyze", "analysis", "analyse"}:
            self._run_analyze_prompt()
            return True
        if lowered in {"workflow", "workflows", "wf"}:
            self._run_workflow_shortcut()
            return True
        if lowered in {"pipeline", "pipelines"}:
            self._run_pipeline_shortcut()
            return True
        if lowered in {"memory", "mem"}:
            self._run_memory_shortcut()
            return True
        if lowered in {"artifacts", "artifact"}:
            self._run_artifacts_shortcut()
            return True
        if lowered in {"builder", "assistant-builder", "assistant_builder"}:
            self._run_builder_shortcut()
            return True
        if lowered in {"docs", "documentation", "document"}:
            self._run_docs_shortcut()
            return True
        if lowered in {"hub", "hub-server", "server"}:
            self._run_hub_server()
            return True
        if lowered in {"hub-client", "hubclient", "hub-client-run", "hub-run"}:
            self._run_hub_client()
            return True
        if lowered in {"hub-pair", "hubpair", "pair-device", "pair"}:
            self._run_hub_pair()
            return True
        if lowered in {"training-eval", "training_eval", "train-eval", "train_eval"}:
            self._run_training_eval()
            return True
        if lowered in {"pipeline-builder", "pipeline_builder", "pipebuilder", "pipebuild"}:
            self._run_pipeline_builder()
            return True
        if lowered in {"workflow-builder", "workflow_builder", "wf-builder", "workflowbuild"}:
            self._run_workflow_builder()
            return True
        if lowered in {"connectors", "connector", "connector-run", "connector-runner"}:
            self._run_connectors()
            return True
        if lowered in {"todo-check", "to-do-check", "todo check", "to-do check"}:
            self._run_todo_check()
            return True
        if lowered in {"todo-list", "to-do-list", "todo list", "to-do list"}:
            self._run_todo_list()
            return True
        if lowered in {"to-do", "todo"}:
            self._run_todo()
            return True
        if lowered in {"workflow-list", "workflow-registry", "workflow-reg", "wf-list"}:
            self._run_workflow_registry()
            return True
        if lowered in {"pipe-verify", "pipeverify", "pipeline-verify"}:
            self._run_pipebuilder_verifier()
            return True
        if lowered in {"kb", "kb-refresh", "kb_refresh", "kbrefresh", "knowledge", "knowledge-base"}:
            self._run_kb_refresh()
            return True
        if lowered in {"tasks", "task"} or lowered.startswith("task "):
            self._handle_task_command(normalized)
            return True
        if lowered.startswith("preset") or lowered in {"p"}:
            preset_name = self._extract_command_arg(normalized)
            self._run_preset(preset_name)
            return True
        if lowered in {"continue", "resume"}:
            self._run_continue()
            return True
        if lowered.startswith("boost"):
            boost_prompt = self._extract_command_arg(normalized)
            if not boost_prompt and sys.stdin.isatty():
                if self._ui_language() == "de":
                    boost_prompt = input("Prompt fuer Boost: ").strip()
                else:
                    boost_prompt = input("Prompt to boost: ").strip()
            if not boost_prompt:
                if self._ui_language() == "de":
                    print("Kein Prompt angegeben.")
                else:
                    print("No prompt provided.")
                return True
            self._run_boost(boost_prompt)
            return True
        if lowered in {"mistral", "m", "copilot", "mistral-copilot"}:
            if self._run_mistral_assist():
                return "shutdown"
            return True
        if lowered in {"llm", "front", "llm_front"}:
            if self._run_llm_front() == "shutdown":
                return "shutdown"
            return True
        if lowered in {"assistant", "assist", "/assistant", "/guide", "guide"}:
            self._run_assistant_wizard()
            return True
        if lowered in {"menu", "menue", "men\u00fc"}:
            self._show_main_menu()
            return True
        if lowered in {"start", "startmenu", "start-menue"}:
            result = self._run_start_menu()
            if result == "shutdown":
                return "shutdown"
            return True
        if lowered in {"harvest", "harvest-wizard", "harvest_wizard", "ernte"}:
            self._run_harvest_wizard()
            return True
        if lowered in {"short-commands", "shortcmd", "shortcmds"}:
            self._show_short_commands()
            return True
        if lowered in {"skip_step", "skip-step", "skipstep"}:
            self._skip_current_pipeline_step()
            return True
        if lowered in {"sync-after-run", "sync-after", "sync"}:
            self._run_sync_after_run()
            return True
        if lowered in {"onboard", "onboarding", "intro", "tour"}:
            self._run_onboarding()
            return True
        return False

    def _handle_short_command(self, normalized: str) -> bool:
        request = parse_short_command(normalized)
        if not request:
            return False
        if request.errors:
            prefix = "Kurzbefehlsfehler" if self._ui_language() == "de" else "Short-command error"
            for error in request.errors:
                print(f"[{prefix}] {error}")
            return True
        if request.unknown_options:
            unknown = ", ".join(f"--{name}" for name in request.unknown_options)
            if self._ui_language() == "de":
                print(f"[Kurzbefehle] Unbekannte Option(en) werden ignoriert: {unknown}")
            else:
                print(f"[Short commands] Unknown option(s) ignored: {unknown}")
        name = request.name
        if name == "status":
            return self._dispatch_short_status(request.args)
        sources = self._coerce_list(request.args.get("source"))
        if not sources:
            if self._ui_language() == "de":
                print("Kurzbefehle brauchen eine Quelle (Pfad).")
            else:
                print("Short commands require a source path.")
            return True
        run_id = str(request.args.get("run_id") or "").strip() or self._make_run_id()
        task = str(request.args.get("task") or "").strip()
        base_args = [
            "--mode",
            "llm-pipeline",
            "--pipeline-run-id",
            run_id,
        ]
        for source in sources:
            base_args.extend(["--pipeline-source", source])
        if task:
            base_args.extend(["--pipeline-task", task])

        mode = self._resolve_short_pipeline_mode(request.args, force_full=name in {"verify", "train"})
        if mode == "full":
            base_args.append("--pipeline-full")
        elif mode == "lite":
            base_args.append("--pipeline-lite")

        if name == "scan":
            self._dispatch_short_scan(base_args, request.args, run_id)
            return True
        if name == "verify":
            self._dispatch_short_verify(base_args, request.args, run_id)
            return True
        if name == "transcribe":
            self._dispatch_short_transcribe(base_args, request.args, run_id)
            return True
        if name == "teach":
            self._dispatch_short_teach(base_args, request.args, run_id)
            return True
        if name == "train":
            self._dispatch_short_train(base_args, request.args, run_id)
            return True
        if self._ui_language() == "de":
            print(f"Unbekannter Kurzbefehl: {name}")
        else:
            print(f"Unknown short command: {name}")
        return True

    def _dispatch_short_scan(self, base_args: list[str], args: dict, run_id: str) -> None:
        cmd = list(base_args)
        cmd.extend(["--pipeline-stop-after", "scan"])
        for lang in self._split_csv(args.get("lang")):
            cmd.extend(["--pipeline-scan-language", lang])
        lang_map = str(args.get("lang_map") or "").strip()
        if lang_map:
            cmd.extend(["--pipeline-scan-language-map", lang_map])
        if self._as_bool(args.get("include_unknown")):
            cmd.append("--pipeline-scan-language-include-unknown")
        self._spawn_run_chappie_async(cmd, f"scan:{run_id}")

    def _dispatch_short_verify(self, base_args: list[str], args: dict, run_id: str) -> None:
        cmd = list(base_args)
        cmd.extend(["--pipeline-stop-after", "verify"])
        manual = self._as_bool(args.get("manual"))
        auto = self._as_bool(args.get("auto"))
        auto_verify = True
        if manual is True:
            auto_verify = False
        if auto is False:
            auto_verify = False
        if auto_verify:
            cmd.append("--pipeline-auto-verify")
        self._spawn_run_chappie_async(cmd, f"verify:{run_id}")

    def _dispatch_short_transcribe(self, base_args: list[str], args: dict, run_id: str) -> None:
        cmd = list(base_args)
        cmd.extend(["--pipeline-transcribe", "--pipeline-stop-after", "transcribe"])
        preset = str(args.get("preset") or "").strip().lower()
        if preset:
            cmd.extend(["--pipeline-transcribe-quality-preset", preset])
        lang = str(args.get("lang") or "").strip()
        if lang:
            cmd.extend(["--pipeline-transcribe-language", lang])
        for lang in self._split_csv(args.get("lang_order")):
            cmd.extend(["--pipeline-transcribe-language-order", lang])
        lang_map = str(args.get("lang_map") or "").strip()
        if lang_map:
            cmd.extend(["--pipeline-scan-language-map", lang_map])
        subtitles = str(args.get("subtitles") or "").strip().lower()
        if subtitles:
            cmd.extend(["--pipeline-transcribe-subtitle-policy", subtitles])
        if self._as_bool(args.get("audit")):
            cmd.append("--pipeline-transcribe-subtitle-audit")
        threshold = self._as_float(args.get("audit_threshold"))
        if threshold is not None:
            cmd.extend(["--pipeline-transcribe-subtitle-audit-threshold", str(threshold)])
        if self._as_bool(args.get("audit_fallback")):
            cmd.append("--pipeline-transcribe-subtitle-audit-fallback")
        if self._as_bool(args.get("ocr")):
            cmd.append("--pipeline-transcribe-ocr-pdf")
        ocr_lang = str(args.get("ocr_lang") or "").strip()
        if ocr_lang:
            cmd.extend(["--pipeline-transcribe-ocr-lang", ocr_lang])
        ocr_policy = str(args.get("ocr_policy") or "").strip().lower()
        if ocr_policy:
            cmd.extend(["--pipeline-transcribe-ocr-policy", ocr_policy])
        self._spawn_run_chappie_async(cmd, f"transcribe:{run_id}")

    def _dispatch_short_teach(self, base_args: list[str], args: dict, run_id: str) -> None:
        cmd = list(base_args)
        cmd.extend(["--pipeline-stop-after", "teach"])
        if self._as_bool(args.get("quality")):
            cmd.append("--pipeline-teach-quality")
        if self._as_bool(args.get("curriculum")):
            cmd.append("--pipeline-curriculum")
        self._spawn_run_chappie_async(cmd, f"teach:{run_id}")

    def _dispatch_short_train(self, base_args: list[str], args: dict, run_id: str) -> None:
        cmd = list(base_args)
        cmd.extend(["--pipeline-stop-after", "train"])
        engine = str(args.get("engine") or "").strip().lower()
        if engine:
            cmd.extend(["--pipeline-train-engine", engine])
        model_id = str(args.get("model_id") or "").strip()
        if model_id:
            cmd.extend(["--pipeline-train-model-id", model_id])
        output_dir = str(args.get("output_dir") or "").strip()
        if output_dir:
            cmd.extend(["--pipeline-train-output-dir", output_dir])
        dataset = str(args.get("dataset") or "").strip()
        if dataset:
            cmd.extend(["--pipeline-train-dataset", dataset])
        extra_args = self._coerce_list(args.get("arg"))
        for item in extra_args:
            cmd.extend(["--pipeline-train-arg", item])
        if self._as_bool(args.get("real")):
            cmd.append("--pipeline-train-real")
        if self._as_bool(args.get("stub")):
            cmd.append("--pipeline-train-stub")
        self._spawn_run_chappie_async(cmd, f"train:{run_id}")

    def _dispatch_short_status(self, args: dict) -> bool:
        if self._as_bool(args.get("overview")):
            self._spawn_run_chappie(["--mode", "overview"])
            return True
        run_id = str(args.get("run_id") or "").strip()
        if run_id:
            self._print_pipeline_status(run_id)
            return True
        self._print_task_list()
        return True

    def _resolve_short_pipeline_mode(self, args: dict, *, force_full: bool) -> Optional[str]:
        if self._as_bool(args.get("full")):
            return "full"
        if self._as_bool(args.get("lite")):
            return "lite"
        if force_full:
            return "full"
        return None

    @staticmethod
    def _coerce_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value if str(item).strip()]
        text = str(value).strip()
        if not text:
            return []
        return [text]

    @staticmethod
    def _split_csv(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            flattened: list[str] = []
            for item in value:
                flattened.extend(ChappieCLI._split_csv(item))
            return flattened
        text = str(value).strip()
        if not text:
            return []
        return [part.strip() for part in text.split(",") if part.strip()]

    @staticmethod
    def _as_bool(value: Any) -> Optional[bool]:
        if value is None:
            return None
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"true", "yes", "on", "1"}:
            return True
        if text in {"false", "no", "off", "0"}:
            return False
        return None

    @staticmethod
    def _as_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return parsed if math.isfinite(parsed) else None

    def _print_pipeline_status(self, run_id: str) -> None:
        status = self._load_pipeline_status(run_id)
        if not status:
            if self._ui_language() == "de":
                print(f"Kein Status fuer Run {run_id} gefunden.")
            else:
                print(f"No status found for run {run_id}.")
            return
        state = status.get("state") or status.get("status") or "-"
        step = self._format_pipeline_progress(status)
        error = status.get("error")
        if self._ui_language() == "de":
            print(f"Run {run_id}: state={state} step={step}")
        else:
            print(f"Run {run_id}: state={state} step={step}")
        if error:
            print(f"Error: {error}")

    def _ui_language(self) -> str:
        return normalize_language(self.settings.get("language", "de"))

    def _get_setting(self, key: str) -> bool:
        return bool(self.settings.get(key, False))

    def _make_run_id(self) -> str:
        timestamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
        return f"{timestamp}_{uuid.uuid4().hex[:8]}"

    def _pipeline_workspace_root(self) -> Path:
        root = str(self.settings.get("pipeline_workspace_root") or "").strip()
        if not root:
            return Path("storage") / "pipelines"
        return Path(root)

    @staticmethod
    def _parse_iso_timestamp(value: Optional[str]) -> Optional[float]:
        if not value:
            return None
        try:
            dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            return None
        return dt.replace(tzinfo=timezone.utc).timestamp()

    def _load_pipeline_step_averages(self) -> dict[str, float]:
        now = time.time()
        if now - self._pipeline_step_averages_at < self._pipeline_step_averages_ttl:
            return dict(self._pipeline_step_averages)
        totals: dict[str, float] = {}
        counts: dict[str, int] = {}
        root = self._pipeline_workspace_root()
        for summary_path in root.glob("*/pipeline_summary.json"):
            try:
                payload = json.loads(summary_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            durations = payload.get("stats", {}).get("step_durations") or {}
            if not isinstance(durations, dict):
                continue
            for step, duration in durations.items():
                try:
                    value = float(duration)
                except (TypeError, ValueError):
                    continue
                if value <= 0:
                    continue
                totals[step] = totals.get(step, 0.0) + value
                counts[step] = counts.get(step, 0) + 1
        averages = {
            step: totals[step] / counts[step] for step in totals if counts.get(step, 0) > 0
        }
        self._pipeline_step_averages = dict(averages)
        self._pipeline_step_averages_at = now
        return averages

    def _estimate_pipeline_eta(self, run_id: str) -> Optional[int]:
        status = self._load_pipeline_status(run_id)
        if not status:
            return None
        steps_requested = status.get("steps_requested")
        if not isinstance(steps_requested, list) or not steps_requested:
            return None
        averages = self._load_pipeline_step_averages()
        if not averages:
            return None
        current_step = status.get("current_step") or status.get("last_step")
        current_index = self._safe_int(
            status.get("current_step_index") or status.get("last_step_index"),
            None,
        )
        if current_index is None and current_step in steps_requested:
            current_index = steps_requested.index(current_step) + 1
        start_idx = max(0, int(current_index or 1) - 1)
        remaining = steps_requested[start_idx:]
        total = 0.0
        for step in remaining:
            duration = averages.get(step)
            if duration:
                total += duration
        started_at = status.get("current_step_started_at")
        if current_step and started_at and current_step in averages:
            started_ts = self._parse_iso_timestamp(started_at)
            if started_ts:
                elapsed = time.time() - started_ts
                if elapsed > 0:
                    total = max(0.0, total - elapsed)
        if total <= 0:
            return None
        return int(total)

    @staticmethod
    def _format_eta(seconds: Optional[int]) -> str:
        if seconds is None:
            return "eta=?"
        if seconds < 60:
            return f"eta~{seconds}s"
        minutes, sec = divmod(seconds, 60)
        if minutes < 60:
            return f"eta~{minutes}m{sec:02d}s"
        hours, minutes = divmod(minutes, 60)
        return f"eta~{hours}h{minutes:02d}m"

    def _show_help_overview(self) -> None:
        print(render_help_overview(self._ui_language()))

    def _show_main_menu(self) -> None:
        self._print_banner()
        self._print_status_bar("main")

    def _run_start_menu(self) -> str | None:
        if not sys.stdin.isatty():
            print("Start menu requires interactive input.")
            return
        node = None
        stack = []
        try:
            while True:
                text, mapping = render_start_menu(
                    self._ui_language(), node=node, show_navigation=True
                )
                print(text)
                try:
                    choice = input("> ").strip().lower()
                except EOFError:
                    self._report_input_closed()
                    return None
                except KeyboardInterrupt:
                    # Ctrl-C should cancel menu navigation, not terminate the
                    # parent CLI.  A second Ctrl-C at the top-level prompt is
                    # still handled by ``run`` as the actual exit gesture.
                    print("\nMenu navigation interrupted.")
                    return None
                if not choice:
                    continue
                if choice in {"q", "quit", "exit"}:
                    break
                if choice in {"back", ".."}:
                    if stack:
                        node = stack.pop()
                        continue
                    break
                selected = mapping.get(choice)
                if not selected:
                    continue
                if selected.children:
                    stack.append(node)
                    node = selected
                    continue
                if selected.action:
                    result = self._dispatch_menu_action(selected.action)
                    if result == "shutdown":
                        return "shutdown"
                    if selected.action == "exit" and self._shutdown_requested:
                        return "shutdown"
        except EOFError:
            # Covers EOF raised by an action-owned submenu (settings, browser,
            # builders, ...), not just the start-menu prompt itself.
            self._report_input_closed()
            return None

    def _dispatch_menu_action(self, action: str) -> str | None:
        method_name = MENU_ACTION_METHODS.get(action)
        handler = getattr(self, method_name, None) if method_name else None
        if not handler:
            return None
        try:
            result = handler()
        except EOFError:
            self._report_input_closed()
            return None
        except KeyboardInterrupt:
            print("\nMenu action interrupted.")
            return None
        if result == "shutdown" or self._shutdown_requested:
            return "shutdown"
        return None

    def _show_short_commands(self) -> None:
        schema = load_short_command_schema()
        commands = schema.get("commands") if isinstance(schema, dict) else None
        if not isinstance(commands, list) or not commands:
            if self._ui_language() == "de":
                print("Keine Kurzbefehle gefunden.")
            else:
                print("No short commands found.")
            return
        if self._ui_language() == "de":
            print("Kurzbefehle:")
        else:
            print("Short commands:")
        for cmd in commands:
            if not isinstance(cmd, dict):
                continue
            name = cmd.get("name")
            summary = cmd.get("summary")
            if not name:
                continue
            if summary:
                print(f"- /{name}: {summary}")
            else:
                print(f"- /{name}")
        print("")
        first_examples = None
        for cmd in commands:
            if not isinstance(cmd, dict):
                continue
            examples = cmd.get("examples")
            if isinstance(examples, list) and examples:
                first_examples = examples
                break
        if first_examples:
            print("Examples:")
            for example in first_examples[:3]:
                print(f"  {example}")

    def _show_help_detail(self, key: str) -> None:
        detail = render_help_detail(key, self._ui_language())
        if not detail:
            if self._ui_language() == "de":
                print("Unbekannter Help-Key. Nutze help fuer die Liste.")
            else:
                print("Unknown help key. Use help for the list.")
            return
        print(detail)
        self._offer_mistral()

    def _extract_help_key(self, text: str) -> Optional[str]:
        normalized = text.strip()
        if normalized.lower() == "help":
            return None
        if "." in normalized:
            parts = normalized.split(".", 1)
            if len(parts) == 2 and parts[1].strip():
                return parts[1].strip()
        parts = normalized.split()
        if len(parts) >= 2:
            return parts[1].strip()
        return None

    def _extract_command_arg(self, text: str) -> Optional[str]:
        parts = text.split(None, 1)
        if len(parts) < 2:
            return None
        return parts[1].strip()

    def _handle_menu_shortcut(self, letter: str) -> str | bool:
        if letter not in list_help_keys():
            return False
        method_name = MENU_SHORTCUT_METHODS.get(letter)
        action = getattr(self, method_name, None) if method_name else None
        if not action:
            return False
        try:
            result = action()
        except EOFError:
            self._report_input_closed()
            return True
        except KeyboardInterrupt:
            print("\nMenu action interrupted.")
            return True
        if result == "shutdown" or self._shutdown_requested:
            return "shutdown"
        return True

    def _spawn_run_chappie(self, args: list[str]) -> int:
        script = Path(__file__).resolve().parents[1] / "scripts" / "run_chappie.py"
        cmd = [sys.executable, str(script)]
        cmd.extend(args)
        return subprocess.run(cmd, check=False).returncode

    def _spawn_run_chappie_async(self, args: list[str], label: str) -> None:
        script = Path(__file__).resolve().parents[1] / "scripts" / "run_chappie.py"
        cmd = [sys.executable, str(script)]
        cmd.extend(args)
        if "--no-run-settings" not in cmd:
            cmd.append("--no-run-settings")
        self._run_background_task(cmd, label)

    def _run_background_task(self, cmd: list[str], label: str) -> None:
        record = self.task_manager.start_task(cmd, label=label)
        if self.interface_manager:
            self.interface_manager.push_status_message(
                f"Task started: {record.task_id} {label}"
            )
        print(f"[Task] Started {record.task_id} ({label}). Log: {record.log_path}")

    def _update_task_status(self, tasks: list[TaskRecord]) -> None:
        running = [task.summary() for task in tasks if task.status == "running"]
        if self.interface_manager:
            self.interface_manager.update_tasks(running)
        for task in tasks:
            if task.status != "running" and task.task_id not in self._completed_task_ids:
                self._completed_task_ids.add(task.task_id)
                message = f"Task {task.task_id} {task.status}: {task.label}"
                if self.interface_manager:
                    self.interface_manager.push_status_message(message)
                print(f"[Task] {message}")

    def _handle_interrupt(self) -> bool:
        if not self.task_manager.latest_running():
            return False
        if self.task_manager.stop_latest():
            if self.interface_manager:
                self.interface_manager.push_status_message("Task interrupted by user.")
            print("[Task] Interrupt sent to running task.")
            return True
        return False

    def _handle_task_command(self, raw: str) -> None:
        parts = raw.split()
        command = parts[0].lower() if parts else ""
        if not parts or command == "tasks" and len(parts) == 1:
            self._print_task_list()
            return
        if command == "tasks":
            self._print_task_list()
            return
        if command != "task":
            self._print_task_list()
            return
        if len(parts) == 1:
            self._print_task_list()
            return
        action = parts[1].lower()
        if action in {"log", "tail"} and len(parts) >= 3:
            self._show_task_log(parts[2])
            return
        if action in {"follow", "f"} and len(parts) >= 3:
            self._follow_task_log(parts[2])
            return
        if action in {"info", "show"} and len(parts) >= 3:
            self._print_task_info(parts[2])
            return
        if action in {"attach"} and len(parts) >= 3:
            self._attach_task(parts[2])
            return
        if action in {"send", "input"} and len(parts) >= 4:
            payload = " ".join(parts[3:])
            self._send_task_input(parts[2], payload)
            return
        if action in {"stop", "kill"} and len(parts) >= 3:
            self._stop_task(parts[2])
            return
        if action in {"list"}:
            self._print_task_list()
            return
        print(
            "Usage: tasks | task log <id> | task follow <id> | task info <id> | "
            "task attach <id> | task send <id> <text> | task stop <id>"
        )

    def _infer_pipeline_run_id(self, record: TaskRecord) -> Optional[str]:
        cmd = record.command or []
        for index, token in enumerate(cmd):
            if token == "--pipeline-run-id" and index + 1 < len(cmd):
                return str(cmd[index + 1])
        return None

    def _load_pipeline_status(self, run_id: str) -> Optional[dict]:
        status_path = self._pipeline_workspace_root() / run_id / "pipeline_status.json"
        if not status_path.exists():
            return None
        try:
            return json.loads(status_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _format_pipeline_progress(self, status: dict) -> str:
        step = status.get("current_step") or status.get("last_step") or "-"
        idx = self._safe_int(
            status.get("current_step_index") or status.get("last_step_index"),
            None,
        )
        steps_requested = status.get("steps_requested") if isinstance(status, dict) else None
        total = len(steps_requested) if isinstance(steps_requested, list) else 0
        if idx is not None and idx > 0 and total:
            return f"{step}({idx}/{total})"
        return str(step)

    def _print_task_list(self) -> None:
        tasks = self.task_manager.list_tasks()
        if not tasks:
            print("[Task] No tasks.")
            return
        print("Tasks:")
        for task in tasks:
            runtime = int(time.time() - task.started_at)
            extra_parts = []
            run_id = self._infer_pipeline_run_id(task)
            if run_id:
                extra_parts.append(f"run={run_id}")
                status = self._load_pipeline_status(run_id)
                if status:
                    extra_parts.append(f"step={self._format_pipeline_progress(status)}")
            eta = self._estimate_pipeline_eta(run_id) if run_id else None
            extra_parts.append(self._format_eta(eta))
            extras = " ".join(extra_parts)
            print(
                f"- {task.task_id} {task.status} pid={task.pid} {task.label} "
                f"({runtime}s) {extras} log={task.log_path}"
            )

    def _show_task_log(self, task_id: str) -> None:
        text = self.task_manager.tail_log(task_id)
        if text is None:
            print(f"[Task] No log found for {task_id}.")
            return
        print(text)

    def _follow_task_log(self, task_id: str) -> None:
        record = self.task_manager.get_task(task_id)
        if not record:
            print(f"[Task] Unknown task: {task_id}.")
            return
        if not record.log_path.exists():
            print(f"[Task] No log found for {task_id}.")
            return
        print(f"[Task] Following {record.log_path} (Ctrl+C to stop).")
        tail = self.task_manager.tail_log(task_id, lines=30)
        if tail:
            print(tail)
        try:
            with record.log_path.open("r", encoding="utf-8", errors="ignore") as handle:
                handle.seek(0, os.SEEK_END)
                while True:
                    line = handle.readline()
                    if line:
                        print(line, end="")
                        continue
                    latest = self.task_manager.get_task(task_id)
                    if latest and latest.status != "running":
                        break
                    time.sleep(0.3)
        except KeyboardInterrupt:
            print("\n[Task] Follow stopped.")

    def _stop_task(self, task_id: str) -> None:
        if self.task_manager.stop_task(task_id):
            print(f"[Task] Stop signal sent to {task_id}.")
        else:
            print(f"[Task] Task not running: {task_id}.")

    def _send_task_input(self, task_id: str, payload: str) -> None:
        text = (payload or "").strip()
        if not text:
            print("[Task] No input provided.")
            return
        if self.task_manager.send_input(task_id, text + "\n"):
            print(f"[Task] Sent input to {task_id}.")
        else:
            print(f"[Task] Input not available for {task_id}.")

    def _print_task_info(self, task_id: str) -> None:
        record = self.task_manager.get_task(task_id)
        if not record:
            print(f"[Task] Unknown task: {task_id}.")
            return
        runtime = int(time.time() - record.started_at)
        print(f"Task {record.task_id}")
        print(f"  Status: {record.status}")
        print(f"  PID: {record.pid}")
        print(f"  Label: {record.label}")
        print(f"  Runtime: {runtime}s")
        print(f"  Log: {record.log_path}")
        if record.command:
            print(f"  Command: {' '.join(record.command)}")
        run_id = self._infer_pipeline_run_id(record)
        if run_id:
            print(f"  Pipeline run: {run_id}")
            status = self._load_pipeline_status(run_id)
            if status:
                print(f"  Pipeline state: {status.get('state')}")
                print(f"  Pipeline step: {self._format_pipeline_progress(status)}")
                started_at = status.get("current_step_started_at")
                if started_at:
                    print(f"  Step started at: {started_at}")
                steps_run = len(status.get('steps_run') or [])
                steps_skipped = len(status.get('steps_skipped') or [])
                total = len(status.get('steps_requested') or [])
                if total:
                    print(f"  Pipeline progress: {steps_run}/{total} (skipped {steps_skipped})")
                eta = self._estimate_pipeline_eta(run_id)
                print(f"  ETA: {self._format_eta(eta)}")

    def _attach_task(self, task_id: str) -> None:
        record = self.task_manager.get_task(task_id)
        if not record:
            print(f"[Task] Unknown task: {task_id}.")
            return
        if not sys.stdin.isatty():
            print("[Task] Attach requires interactive input; falling back to log follow.")
            self._follow_task_log(task_id)
            return
        if not record.log_path.exists():
            print(f"[Task] No log found for {task_id}.")
            return
        run_id = self._infer_pipeline_run_id(record)
        print("[Task] Attach mode. Commands: /quit /stop /skip /send <text>")
        print("[Task] Log follow active (Ctrl+C to detach).")
        tail = self.task_manager.tail_log(task_id, lines=30)
        if tail:
            print(tail)
        last_status_ts = 0.0
        try:
            with record.log_path.open("r", encoding="utf-8", errors="ignore") as handle:
                handle.seek(0, os.SEEK_END)
                while True:
                    line = handle.readline()
                    if line:
                        print(line, end="")
                    else:
                        time.sleep(0.2)
                    now = time.time()
                    if run_id and now - last_status_ts > 5:
                        status = self._load_pipeline_status(run_id)
                        if status:
                            eta = self._estimate_pipeline_eta(run_id)
                            print(
                                f"[Attach] run={run_id} state={status.get('state')} "
                                f"step={self._format_pipeline_progress(status)} {self._format_eta(eta)}"
                            )
                        last_status_ts = now
                    if sys.stdin.isatty():
                        ready, _, _ = select.select([sys.stdin], [], [], 0)
                        if ready:
                            user_line = sys.stdin.readline()
                            if not user_line:
                                break
                            command = user_line.strip()
                            if not command:
                                continue
                            if command in {"/quit", "/q"}:
                                break
                            if command in {"/stop", "/kill"}:
                                self._stop_task(task_id)
                                continue
                            if command in {"/skip"} and run_id:
                                self._request_skip_for_run(run_id)
                                continue
                            if command.startswith("/send "):
                                payload = command[len("/send ") :].strip()
                                if payload:
                                    self._send_task_input(task_id, payload)
                                continue
                            self._send_task_input(task_id, command)
                    latest = self.task_manager.get_task(task_id)
                    if latest and latest.status != "running":
                        break
        except KeyboardInterrupt:
            print("\n[Task] Attach stopped.")

    def _run_analyze_prompt(self) -> None:
        if not sys.stdin.isatty():
            print("No interactive input available.")
            return
        if self._ui_language() == "de":
            prompt = input("Aufgabe: ").strip()
        else:
            prompt = input("Task: ").strip()
        if not prompt:
            if self._ui_language() == "de":
                print("Keine Aufgabe angegeben.")
            else:
                print("No task provided.")
            return
        response = self.core.execute(prompt)
        self._print_output(response)

    def _run_workflow_shortcut(self) -> None:
        self._print_status_bar("workflow")
        self._spawn_run_chappie_async(
            ["--mode", "workflow", "--workflow-skip-llm"],
            "workflow (LLM experimental steps skipped)",
        )

    def _run_hub_server(self) -> None:
        self._print_status_bar("hub")
        script = Path(__file__).resolve().parents[1] / "scripts" / "chappie_hub.py"
        self._run_background_task([sys.executable, str(script)], "hub_server")

    def _run_hub_client(self) -> None:
        self._print_status_bar("hub_client")
        script = Path(__file__).resolve().parents[1] / "scripts" / "hub_client.py"
        if sys.stdin.isatty():
            self._run_interactive_subprocess(
                [sys.executable, str(script), "--action", "status"],
                "HubClient",
            )
        else:
            self._run_background_task([sys.executable, str(script), "--action", "status"], "hub_client")

    def _run_hub_pair(self) -> None:
        self._print_status_bar("hub_pair")
        script = Path(__file__).resolve().parents[1] / "scripts" / "hub_pair_device.py"
        if not script.exists():
            print(f"[HubPair] Missing pairing script: {script}")
            return
        if not sys.stdin.isatty():
            self._run_background_task([sys.executable, str(script), "--help"], "hub_pair")
            return

        language = self._ui_language()
        def read(prompt: str) -> Optional[str]:
            try:
                return input(prompt).strip()
            except (EOFError, KeyboardInterrupt):
                print("\n[HubPair] Untermenue abgebrochen; Chappie laeuft weiter.")
                return None

        while True:
            if language == "de":
                print("Hub Pairing: 1) Request  2) Approve  3) Import  q) Zurueck")
                raw_choice = read("Auswahl: ")
            else:
                print("Hub pairing: 1) Request  2) Approve  3) Import  q) Back")
                raw_choice = read("Choice: ")
            if raw_choice is None:
                return
            choice = raw_choice.lower()
            if choice in {"q", "quit", "back", "exit", ""}:
                return

            if choice in {"1", "request", "r"}:
                cmd = [sys.executable, str(script), "--action", "request"]
                if language == "de":
                    device_id = read("Device-ID (leer = Standard): ")
                    label = read("Label (optional): ")
                    output = read("Request-Datei (optional): ")
                    lock = read("An Hub binden? [y/N]: ")
                else:
                    device_id = read("Device id (empty = default): ")
                    label = read("Label (optional): ")
                    output = read("Request file (optional): ")
                    lock = read("Lock to hub? [y/N]: ")
                if any(value is None for value in (device_id, label, output, lock)):
                    return
                lock = lock.lower()
                if device_id:
                    cmd.extend(["--device-id", device_id])
                if label:
                    cmd.extend(["--label", label])
                if output:
                    cmd.extend(["--output", output])
                if lock in {"y", "yes", "ja"}:
                    cmd.append("--lock-to-hub")
                self._run_interactive_subprocess(cmd, "HubPair")
                continue

            if choice in {"2", "approve", "a"}:
                if language == "de":
                    request = read("Request-Datei: ")
                    output = read("Cert-Datei (optional): ")
                else:
                    request = read("Request file: ")
                    output = read("Cert file (optional): ")
                if request is None or output is None:
                    return
                if not request:
                    print("Request file is required." if language != "de" else "Request-Datei ist erforderlich.")
                    continue
                cmd = [sys.executable, str(script), "--action", "approve", "--request", request]
                if output:
                    cmd.extend(["--output", output])
                self._run_interactive_subprocess(cmd, "HubPair")
                continue

            if choice in {"3", "import", "i"}:
                if language == "de":
                    cert = read("Cert-Datei: ")
                    apply_host = read("Hub-Host uebernehmen? [y/N]: ")
                    apply_port = read("Hub-Port uebernehmen? [y/N]: ")
                    import_ca = read("In CA-Speicher importieren? [y/N]: ")
                else:
                    cert = read("Cert file: ")
                    apply_host = read("Apply hub host? [y/N]: ")
                    apply_port = read("Apply hub port? [y/N]: ")
                    import_ca = read("Import into CA store? [y/N]: ")
                if any(value is None for value in (cert, apply_host, apply_port, import_ca)):
                    return
                apply_host = apply_host.lower()
                apply_port = apply_port.lower()
                import_ca = import_ca.lower()
                if not cert:
                    print("Cert file is required." if language != "de" else "Cert-Datei ist erforderlich.")
                    continue
                cmd = [sys.executable, str(script), "--action", "import", "--cert", cert]
                if apply_host in {"y", "yes", "ja"}:
                    cmd.append("--apply-host")
                if apply_port in {"y", "yes", "ja"}:
                    cmd.append("--apply-port")
                if import_ca in {"y", "yes", "ja"}:
                    cmd.append("--import-ca")
                self._run_interactive_subprocess(cmd, "HubPair")
                continue

            print("Unbekannte Auswahl." if language == "de" else "Unknown choice.")

    def _run_training_eval(self) -> None:
        self._print_status_bar("training_eval")
        if not sys.stdin.isatty():
            self._spawn_run_chappie(["--mode", "training-eval"])
            return
        if self._ui_language() == "de":
            print("Training Eval: Workspace A/B oder Report-Pfade angeben.")
            workspace_a = input("Workspace A (optional): ").strip()
            workspace_b = input("Workspace B (optional): ").strip()
            report_a = input("training_report A (optional): ").strip()
            report_b = input("training_report B (optional): ").strip()
            strict = input("Strict mode? (y/N): ").strip().lower() in {"y", "yes", "ja"}
        else:
            print("Training Eval: provide workspace A/B or report paths.")
            workspace_a = input("Workspace A (optional): ").strip()
            workspace_b = input("Workspace B (optional): ").strip()
            report_a = input("training_report A (optional): ").strip()
            report_b = input("training_report B (optional): ").strip()
            strict = input("Strict mode? (y/N): ").strip().lower() in {"y", "yes"}
        if not any((workspace_a, workspace_b, report_a, report_b)):
            if self._ui_language() == "de":
                print("Keine Reports oder Workspaces angegeben; Training Eval abgebrochen.")
            else:
                print("No reports or workspaces provided; training eval cancelled.")
            return
        cmd = ["--mode", "training-eval"]
        if workspace_a:
            cmd.extend(["--training-eval-workspace-a", workspace_a])
        if workspace_b:
            cmd.extend(["--training-eval-workspace-b", workspace_b])
        if report_a:
            cmd.extend(["--training-eval-report-a", report_a])
        if report_b:
            cmd.extend(["--training-eval-report-b", report_b])
        if strict:
            cmd.append("--training-eval-strict")
        self._spawn_run_chappie(cmd)

    def _run_pipeline_builder(self) -> None:
        self._print_status_bar("pipeline_builder")
        script = Path(__file__).resolve().parents[1] / "scripts" / "pipeline_builder.py"
        if sys.stdin.isatty():
            self._run_interactive_subprocess(
                [sys.executable, str(script), "--tui"],
                "PipelineBuilder",
            )
        else:
            self._run_background_task([sys.executable, str(script)], "pipeline_builder")

    def _run_workflow_builder(self) -> None:
        self._print_status_bar("workflow_builder")
        script = Path(__file__).resolve().parents[1] / "scripts" / "workflow_builder.py"
        if sys.stdin.isatty():
            self._run_interactive_subprocess(
                [sys.executable, str(script)],
                "WorkflowBuilder",
            )
        else:
            self._run_background_task([sys.executable, str(script)], "workflow_builder")

    def _run_connectors(self) -> None:
        self._print_status_bar("connectors")
        script = Path(__file__).resolve().parents[1] / "scripts" / "connectors.py"
        if sys.stdin.isatty():
            self._run_interactive_subprocess(
                [sys.executable, str(script)],
                "Connectors",
            )
        else:
            self._run_background_task([sys.executable, str(script)], "connectors")

    def _run_todo(self) -> None:
        self._print_status_bar("todo")
        script = Path(__file__).resolve().parents[1] / "scripts" / "chappie_todo.py"
        plan_path = str(self.settings.get("todo_plan_path") or "").strip()
        mode = str(self.settings.get("todo_mode") or "max-performance").strip()
        cmd = [sys.executable, str(script)]
        if plan_path:
            cmd.extend(["--plan", plan_path])
        if mode:
            cmd.extend(["--mode", mode])
        max_parallel = self.settings.get("todo_max_parallel")
        if isinstance(max_parallel, int) and max_parallel:
            cmd.extend(["--max-parallel", str(max_parallel)])
        max_gpu_parallel = self.settings.get("todo_max_gpu_parallel")
        if isinstance(max_gpu_parallel, int):
            cmd.extend(["--max-gpu-parallel", str(max_gpu_parallel)])
        if sys.stdin.isatty():
            if self._ui_language() == "de":
                prompt = "Todo-Runner starten: [b]=Hintergrund, [v]=Vordergrund, [l]=Liste, [q]=Abbrechen: "
            else:
                prompt = "Start todo runner: [b]=background, [f]=foreground, [l]=list, [q]=cancel: "
            choice = input(prompt).strip().lower()
            if choice in {"l", "list"}:
                self._run_todo_list()
                return
            if choice in {"q", "quit", "n", "no"}:
                return
            if choice in {"v", "f", "front", "foreground"}:
                subprocess.run(cmd, check=False)
                return
            if choice not in {"b", "background"}:
                if self._ui_language() == "de":
                    print("Unbekannte Todo-Auswahl; nichts gestartet.")
                else:
                    print("Unknown todo choice; nothing started.")
                return
        else:
            subprocess.run(cmd, check=False)
            return
        self._run_background_task(cmd, "todo")

    def _run_todo_list(self) -> None:
        self._print_status_bar("todo")
        script = Path(__file__).resolve().parents[1] / "scripts" / "chappie_todo.py"
        plan_path = str(self.settings.get("todo_plan_path") or "").strip()
        cmd = [sys.executable, str(script), "--list"]
        if plan_path:
            cmd.extend(["--plan", plan_path])
        try:
            subprocess.run(cmd, check=False)
        except Exception as exc:
            if self._ui_language() == "de":
                print(f"Todo-Liste konnte nicht geladen werden: {exc}")
            else:
                print(f"Failed to load todo list: {exc}")

    def _run_todo_check(self) -> None:
        self._print_status_bar("todo")
        script = Path(__file__).resolve().parents[1] / "scripts" / "chappie_todo.py"
        plan_path = str(self.settings.get("todo_plan_path") or "").strip()
        cmd = [sys.executable, str(script), "--check"]
        if plan_path:
            cmd.extend(["--plan", plan_path])
        try:
            subprocess.run(cmd, check=False)
        except Exception as exc:
            if self._ui_language() == "de":
                print(f"Todo-Check konnte nicht geladen werden: {exc}")
            else:
                print(f"Failed to run todo check: {exc}")

    def _run_pipebuilder_verifier(self) -> None:
        self._print_status_bar("pipeline")
        script = Path(__file__).resolve().parents[1] / "scripts" / "auto_pipebuilder_verifier.py"
        self._run_background_task([sys.executable, str(script)], "pipebuilder_verify")

    def _run_pipeline_shortcut(self) -> None:
        if not sys.stdin.isatty():
            print("Pipeline shortcut requires interactive input.")
            return
        if self._ui_language() == "de":
            use_builder = (
                input("Pipeline mit Template-Builder starten? [y/N]: ").strip().lower()
                in {"y", "yes", "ja"}
            )
        else:
            use_builder = (
                input("Start pipeline with template builder? [y/N]: ").strip().lower()
                in {"y", "yes"}
            )
        if use_builder:
            self._run_pipeline_builder()
            return
        self._print_status_bar("pipeline")
        if self._ui_language() == "de":
            source = input("Pipeline-Quelle (Pfad): ").strip()
            task = input("Task (optional): ").strip()
            mode = input("Mode (lite/full) [lite]: ").strip().lower()
        else:
            source = input("Pipeline source (path): ").strip()
            task = input("Task (optional): ").strip()
            mode = input("Mode (lite/full) [lite]: ").strip().lower()
        if not source:
            if self._ui_language() == "de":
                print("Kein Pfad angegeben.")
            else:
                print("No source path provided.")
            return
        if mode not in {"", "lite", "full"}:
            if self._ui_language() == "de":
                print("Ungueltiger Pipeline-Modus. Erlaubt: lite oder full.")
            else:
                print("Invalid pipeline mode. Allowed: lite or full.")
            return
        extra_presets: List[str] = []
        presets = get_pipeline_presets(self.settings)
        if presets:
            preset_names = sorted(presets.keys())
            default_presets = self.settings.get("pipeline_preset_default")
            default_hint = ""
            if isinstance(default_presets, str) and default_presets.strip():
                default_hint = default_presets.strip()
            elif isinstance(default_presets, list):
                default_hint = ", ".join(str(item) for item in default_presets if str(item).strip())
            if self._ui_language() == "de":
                print("Pipeline-Presets (optional):")
            else:
                print("Pipeline presets (optional):")
            if default_hint:
                if self._ui_language() == "de":
                    print(f"Default: {default_hint}")
                else:
                    print(f"Default: {default_hint}")
            print(", ".join(preset_names))
            if self._ui_language() == "de":
                raw = input("Extra-Presets (kommagetrennt, leer = skip): ").strip()
            else:
                raw = input("Extra presets (comma-separated, empty = skip): ").strip()
            if raw:
                tokens = [item.strip() for item in raw.replace(" ", ",").split(",")]
                extra_presets = [item for item in tokens if item]
        run_id = self._make_run_id()
        args = [
            "--mode",
            "llm-pipeline",
            "--pipeline-run-id",
            run_id,
            "--pipeline-source",
            source,
            "--pipeline-auto-verify",
        ]
        if task:
            args.extend(["--pipeline-task", task])
        if mode == "full":
            args.append("--pipeline-full")
        else:
            args.append("--pipeline-lite")
        for preset in extra_presets:
            args.extend(["--pipeline-preset", preset])
        self._spawn_run_chappie_async(args, f"pipeline:{run_id}")

    def _run_memory_shortcut(self) -> None:
        if not sys.stdin.isatty():
            self._spawn_run_chappie(["--mode", "memory-stats"])
            return
        if self._ui_language() == "de":
            choice = input("Memory: 1) Stats 2) Query [1]: ").strip()
        else:
            choice = input("Memory: 1) Stats 2) Query [1]: ").strip()
        if choice in {"q", "quit", "back", "exit"}:
            return
        if choice in {"2", "query"}:
            if self._ui_language() == "de":
                query = input("Suchtext: ").strip()
            else:
                query = input("Query text: ").strip()
            if not query:
                return
            self._spawn_run_chappie(["--mode", "memory-query", "--memory-text", query])
            return
        if choice not in {"", "1", "stats"}:
            if self._ui_language() == "de":
                print("Unbekannte Memory-Auswahl.")
            else:
                print("Unknown memory choice.")
            return
        self._spawn_run_chappie(["--mode", "memory-stats"])

    def _run_artifacts_shortcut(self) -> None:
        self._spawn_run_chappie(["--mode", "artifacts"])

    def _run_assistant_wizard(self) -> None:
        self._print_status_bar("assistant")
        from interfaces.assistant_cli import run_assistant

        run_assistant(
            None,
            auto_confirm=False,
            dry_run=False,
            delete_sources=False,
            delete_inbox=False,
            full_pipeline=False,
        )

    def _run_harvest_wizard(self) -> None:
        self._print_status_bar("harvest")
        from interfaces.assistant_cli import run_harvest_wizard

        run_harvest_wizard()

    def _skip_current_pipeline_step(self) -> None:
        pipelines_root = Path("storage") / "pipelines"
        if not pipelines_root.exists():
            if self._ui_language() == "de":
                print("Keine Pipeline-Workspaces gefunden.")
            else:
                print("No pipeline workspaces found.")
            return

        latest_path: Optional[Path] = None
        latest_payload: Optional[dict] = None
        latest_mtime = 0.0
        for status_path in pipelines_root.glob("*/pipeline_status.json"):
            try:
                payload = json.loads(status_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if str(payload.get("state") or "").lower() != "running":
                continue
            try:
                mtime = status_path.stat().st_mtime
            except OSError:
                continue
            if mtime >= latest_mtime:
                latest_mtime = mtime
                latest_path = status_path
                latest_payload = payload

        if not latest_path or not latest_payload:
            if self._ui_language() == "de":
                print("Keine laufende Pipeline gefunden.")
            else:
                print("No running pipeline found.")
            return

        workspace = latest_path.parent
        run_id = str(latest_payload.get("run_id") or workspace.name)
        current_step = str(latest_payload.get("current_step") or "current")
        requested_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        skip_path = workspace / "pipeline_skip.json"
        payload = {
            "run_id": run_id,
            "step": current_step,
            "requested_at": requested_at,
        }
        skip_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        if self._ui_language() == "de":
            print(f"Skip-Request fuer Step '{current_step}' gesetzt (Run {run_id}).")
        else:
            print(f"Skip request set for step '{current_step}' (run {run_id}).")

    def _request_skip_for_run(self, run_id: str, step: Optional[str] = None) -> bool:
        workspace = self._pipeline_workspace_root() / run_id
        status = self._load_pipeline_status(run_id)
        current_step = step or (status.get("current_step") if status else None) or "current"
        requested_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        skip_path = workspace / "pipeline_skip.json"
        payload = {
            "run_id": run_id,
            "step": str(current_step),
            "requested_at": requested_at,
        }
        try:
            skip_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
        except Exception:
            return False
        if self._ui_language() == "de":
            print(f"Skip-Request fuer Step '{current_step}' gesetzt (Run {run_id}).")
        else:
            print(f"Skip request set for step '{current_step}' (run {run_id}).")
        return True

    def _run_sync_after_run(self) -> None:
        script = Path(__file__).resolve().parents[1] / "scripts" / "sync_chappie_dirs.py"
        if not script.exists():
            print("[Sync] Missing sync script.")
            return
        cmd = [
            sys.executable,
            str(script),
            "--wait-for-resume",
            "--ram-capsule",
            "--resume-after",
        ]
        self._run_background_task(cmd, label="sync-after-run")

    def _run_builder_shortcut(self) -> None:
        if not sys.stdin.isatty():
            print("Builder shortcut requires interactive input.")
            return
        if self._ui_language() == "de":
            spec_path = input("Assistant-Spec (Pfad): ").strip()
        else:
            spec_path = input("Assistant spec (path): ").strip()
        if not spec_path:
            return
        self._spawn_run_chappie(["--mode", "assistant-builder", "--assistant-spec", spec_path])

    def _run_workflow_registry(self) -> None:
        script = Path(__file__).resolve().parents[1] / "scripts" / "workflow_registry.py"
        if not script.exists():
            print("[Workflow] Missing registry script.")
            return
        cmd = [sys.executable, str(script)]
        self._run_background_task(cmd, label="workflow-registry")

    def _run_docs_shortcut(self) -> None:
        candidate_docs = [
            "README.md",
            "BENUTZER_DOKUMENTATION.md",
            "PROJECT_GLOSSARY.md",
        ]
        docs = [doc for doc in candidate_docs if (PROJECT_ROOT / doc).is_file()]
        if self._ui_language() == "de":
            print("Docs:")
        else:
            print("Docs:")
        for doc in docs:
            print(f"- {doc}")

    def _run_kb_refresh(self) -> None:
        self._print_status_bar("kb_refresh")
        script = Path(__file__).resolve().parents[1] / "scripts" / "kb_refresh.py"
        cmd = [sys.executable, str(script), "--docs", "--code"]
        self._run_background_task(cmd, "kb_refresh")

    def _run_onboarding(self) -> None:
        self._print_status_bar("onboarding")
        print(render_onboarding(self._ui_language()))

    def _run_terminal(self) -> None:
        if not sys.stdin.isatty():
            print("Terminal requires interactive input.")
            return
        shell = os.environ.get("SHELL") or "bash"
        print("[Terminal] Type 'exit' to return to Chappie.")
        self._run_interactive_subprocess([shell], "Terminal")

    @staticmethod
    def _run_interactive_subprocess(command: list[str], label: str) -> int:
        """Run a nested TTY tool without letting Ctrl-C kill the parent CLI."""
        try:
            return subprocess.run(command, check=False).returncode
        except KeyboardInterrupt:
            print(f"\n[{label}] Untermenue abgebrochen; Chappie laeuft weiter.")
            return 130
        except Exception as exc:
            print(f"[{label}] Error: {exc}")
            return 1

    def _run_doc_browser(self) -> None:
        if not sys.stdin.isatty():
            print("Browser requires interactive input.")
            return
        candidate_roots = [
            PROJECT_ROOT / "README.md",
            PROJECT_ROOT / "BENUTZER_DOKUMENTATION.md",
            PROJECT_ROOT / "PROJECT_GLOSSARY.md",
        ]
        roots = [path for path in candidate_roots if path.is_file()]
        if self._ui_language() == "de":
            print("Chappie Browser (Docs)")
        else:
            print("Chappie Browser (Docs)")
        help_root = PROJECT_ROOT / "help"
        current = help_root if help_root.is_dir() else PROJECT_ROOT
        stack: list[Path] = []

        def list_entries(path: Path) -> list[Path]:
            if path.is_dir():
                dirs = sorted([p for p in path.iterdir() if p.is_dir()])
                files = sorted([p for p in path.iterdir() if p.is_file() and p.suffix == ".md"])
                return dirs + files
            return []

        def read_file(path: Path) -> None:
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except Exception as exc:
                print(f"[Browser] Error: {exc}")
                return
            page = 30
            index = 0
            while index < len(lines):
                chunk = lines[index : index + page]
                for line in chunk:
                    print(line)
                index += page
                if index >= len(lines):
                    break
                if input("More? [Enter/q]: ").strip().lower() in {"q", "quit", "n"}:
                    break

        while True:
            print("")
            print(f"[Path] {current}")
            entries = list_entries(current)
            for idx, entry in enumerate(entries, start=1):
                suffix = "/" if entry.is_dir() else ""
                print(f"{idx}) {entry.name}{suffix}")
            if current == help_root and help_root.is_dir():
                for idx, root in enumerate(roots, start=len(entries) + 1):
                    print(f"{idx}) {root}")
            choice = input("> ").strip().lower()
            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice in {"back", ".."}:
                if stack:
                    current = stack.pop()
                else:
                    break
                continue
            if not choice.isdigit():
                continue
            index = int(choice) - 1
            if 0 <= index < len(entries):
                selected = entries[index]
                if selected.is_dir():
                    stack.append(current)
                    current = selected
                else:
                    read_file(selected)
                continue
            if current == help_root and help_root.is_dir():
                offset = len(entries)
                root_index = index - offset
                if 0 <= root_index < len(roots):
                    selected = roots[root_index]
                    if selected.is_dir():
                        stack.append(current)
                        current = selected
                    else:
                        read_file(selected)

    def _run_venv_tool(self) -> None:
        if not sys.stdin.isatty():
            print("Venv tool requires interactive input.")
            return
        default = ".venv"
        if self._ui_language() == "de":
            path_raw = input(f"Venv-Pfad [{default}]: ").strip()
        else:
            path_raw = input(f"Venv path [{default}]: ").strip()
        path = Path(path_raw or default)
        if path.exists():
            print(f"[Venv] Exists: {path}")
        else:
            if self._ui_language() == "de":
                if not self._confirm_simple("Venv erstellen?", True):
                    return
            else:
                if not self._confirm_simple("Create venv?", True):
                    return
            try:
                subprocess.run([sys.executable, "-m", "venv", str(path)], check=True)
                print(f"[Venv] Created: {path}")
            except Exception as exc:
                print(f"[Venv] Error: {exc}")
                return
        if os.name == "nt":
            activation = f"{path}\\Scripts\\activate"
        else:
            activation = f"source {path}/bin/activate"
        if self._ui_language() == "de":
            print(f"Aktivieren: {activation}")
        else:
            print(f"Activate: {activation}")

    def _run_docker_tool(self) -> None:
        if not sys.stdin.isatty():
            print("Docker tool requires interactive input.")
            return
        if not shutil.which("docker"):
            print("[Docker] docker not found in PATH.")
            return
        try:
            subprocess.run(["docker", "--version"], check=False)
        except Exception as exc:
            print(f"[Docker] Error: {exc}")
            return
        if self._ui_language() == "de":
            if not self._confirm_simple("docker ps anzeigen?", False):
                return
        else:
            if not self._confirm_simple("Show docker ps?", False):
                return
        subprocess.run(["docker", "ps"], check=False)

    def _confirm_simple(self, question: str, default: bool) -> bool:
        hint = "Y/n" if default else "y/N"
        while True:
            try:
                response = input(f"{question} ({hint}): ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\nConfirmation cancelled.")
                return False
            if not response:
                return default
            if response in {"y", "yes"}:
                return True
            if response in {"n", "no"}:
                return False

    def _run_boost_shortcut(self) -> None:
        if not sys.stdin.isatty():
            print("Boost shortcut requires interactive input.")
            return
        if self._ui_language() == "de":
            prompt = input("Boost-Prompt: ").strip()
        else:
            prompt = input("Boost prompt: ").strip()
        if not prompt:
            return
        self._run_boost(prompt)

    def _run_preset_shortcut(self) -> None:
        if not sys.stdin.isatty():
            self._run_preset(None)
            return
        if self._ui_language() == "de":
            name = input("Preset (list/human/llm/balanced): ").strip()
        else:
            name = input("Preset (list/human/llm/balanced): ").strip()
        self._run_preset(name or None)

    def _preset_definitions(self) -> dict:
        language = self._ui_language()
        balanced = {
            "auto_boost": True,
            "auto_boost_llm_answer": False,
            "auto_boost_show_prompt": True,
            "auto_boost_show_warnings": True,
            "cli_show_summary": True,
            "cli_show_json": True,
            "offer_mistral_on_help": True,
            "llm_front_enabled": False,
            "auto_start_llm_front": False,
            "auto_start_mistral": False,
            "llm_front_orchestrate": True,
            "wizard_show_help": True,
            "wizard_recommend": True,
            "boost_llm_strategy": "fallback",
            "boost_answer_thinking_mode": "fast",
            "boost_answer_max_tokens": 128,
            "boost_answer_max_chars": 800,
        }
        return {
            "balanced": {
                "title": {
                    "de": "Ausgewogen (Standard, Mensch + LLM)",
                    "en": "Balanced (default, human + LLM)",
                },
                "settings": balanced,
            },
            "human": {
                "title": {
                    "de": "Mensch (kompakt, wenig JSON)",
                    "en": "Human (compact, less JSON)",
                },
                "settings": {
                    **balanced,
                    "cli_show_json": False,
                },
            },
            "llm": {
                "title": {
                    "de": "LLM (maschinenfreundlich, JSON only)",
                    "en": "LLM (machine-friendly, JSON only)",
                },
                "settings": {
                    **balanced,
                    "cli_show_summary": False,
                    "cli_show_json": True,
                    "auto_boost_show_prompt": False,
                    "auto_boost_show_warnings": False,
                    "offer_mistral_on_help": False,
                    "auto_start_llm_front": False,
                    "wizard_show_help": False,
                    "wizard_recommend": False,
                },
            },
        }

    def _run_preset(self, name: Optional[str]) -> None:
        presets = self._preset_definitions()
        language = self._ui_language()
        normalized = (name or "").strip().lower()
        if not normalized or normalized in {"list", "ls", "?"}:
            if language == "de":
                print("Preset-Profile:")
            else:
                print("Preset profiles:")
            for key, meta in presets.items():
                title = meta["title"].get(language, meta["title"].get("en", key))
                print(f"- {key}: {title}")
            if language == "de":
                print("Nutzung: preset <name>")
            else:
                print("Usage: preset <name>")
            return

        preset = presets.get(normalized)
        if not preset:
            if language == "de":
                print(f"Unbekanntes Preset: {normalized}")
            else:
                print(f"Unknown preset: {normalized}")
            self._run_preset(None)
            return

        updates = dict(preset["settings"])
        updates["ui_preset"] = normalized
        merged = DEFAULT_SETTINGS.copy()
        merged.update(self.settings)
        merged.update(updates)
        save_settings(merged)
        self.settings = load_settings()
        if language == "de":
            print(f"Preset aktiviert: {normalized}")
        else:
            print(f"Preset activated: {normalized}")

    def _offer_mistral(self) -> None:
        if not self._get_setting("offer_mistral_on_help"):
            return
        if not sys.stdin.isatty():
            if self._ui_language() == "de":
                print("Hinweis: tippe 'mistral' fuer weitere Erklaerungen.")
            else:
                print("Tip: type 'mistral' for further explanations.")
            return
        if self._ui_language() == "de":
            prompt = "Mistral fuer weitere Erklaerungen laden? [y/N]: "
        else:
            prompt = "Load Mistral for more explanations? [y/N]: "
        try:
            answer = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nMistral prompt cancelled.")
            return
        if answer in {"y", "yes"}:
            self._run_mistral_assist()

    def _run_settings_menu(self) -> None:
        if not sys.stdin.isatty():
            print(json.dumps(self.settings, ensure_ascii=False, indent=2))
            return

        pending = dict(self.settings)
        while True:
            self._print_status_bar("settings")
            language = normalize_language(pending.get("language", "de"))
            advanced = bool(pending.get("advanced_mode", False))
            if language == "de":
                print("")
                print("Einstellungen")
                print("1) Verhalten")
                print("2) Faehigkeiten")
                print("3) Features")
                print("4) Runs/Workflows")
                print(f"5) Advanced Mode: {self._flag(advanced)}")
                if advanced:
                    print("6) Erweiterte Optionen")
                    print("7) Speichern und beenden")
                    print("8) Abbrechen")
                else:
                    print("6) Speichern und beenden")
                    print("7) Abbrechen")
                choice = input("> ").strip()
            else:
                print("")
                print("Settings")
                print("1) Behavior")
                print("2) Capabilities")
                print("3) Features")
                print("4) Runs/Workflows")
                print(f"5) Advanced mode: {self._flag(advanced)}")
                if advanced:
                    print("6) Advanced options")
                    print("7) Save and exit")
                    print("8) Cancel")
                else:
                    print("6) Save and exit")
                    print("7) Cancel")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break

            if choice == "1":
                self._run_behavior_settings(pending)
            elif choice == "2":
                self._run_capability_settings(pending)
            elif choice == "3":
                self._run_feature_settings(pending)
            elif choice == "4":
                self._run_run_settings(pending)
            elif choice == "5":
                pending["advanced_mode"] = not advanced
            elif advanced and choice == "6":
                self._run_advanced_settings(pending)
            elif (not advanced and choice == "6") or (advanced and choice == "7"):
                save_settings(pending)
                self.settings = load_settings()
                if language == "de":
                    print("Gespeichert.")
                else:
                    print("Saved.")
                break
            elif (not advanced and choice == "7") or (advanced and choice == "8"):
                break
            else:
                continue

    @staticmethod
    def _flag(value: bool) -> str:
        return "[*]" if value else "[ ]"

    @staticmethod
    def _format_optional_int(value: object) -> str:
        if value is None:
            return "-"
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return "-"

    @staticmethod
    def _format_optional_float(value: object) -> str:
        if value is None:
            return "-"
        try:
            return f"{float(value):.3f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError):
            return "-"

    @staticmethod
    def _format_optional_str(value: object) -> str:
        if value is None:
            return "-"
        text = str(value).strip()
        return text if text else "-"

    def _run_behavior_settings(self, pending: dict) -> None:
        while True:
            language = normalize_language(pending.get("language", "de"))
            model_langs = parse_language_list(pending.get("model_languages"))
            auto_boost = bool(pending.get("auto_boost", False))
            reasoning_mode = str(pending.get("reasoning_mode", "auto") or "auto").lower()
            if reasoning_mode not in {"auto", "fast", "deep"}:
                reasoning_mode = "auto"
            fast_tokens = pending.get("reasoning_max_tokens_fast")
            deep_tokens = pending.get("reasoning_max_tokens_deep")

            if language == "de":
                print("")
                print("Verhalten")
                print(f"1) Sprache (UI): {language}")
                print(f"2) Modellsprachen: {format_language_list(model_langs)}")
                print(f"3) Auto Chat Boost: {self._flag(auto_boost)}")
                print(f"4) Reasoning Auto: {self._flag(reasoning_mode == 'auto')}")
                print(f"5) Reasoning Schnell: {self._flag(reasoning_mode == 'fast')}")
                print(f"6) Reasoning Tief: {self._flag(reasoning_mode == 'deep')}")
                print(f"7) Max Tokens (Fast): {self._format_optional_int(fast_tokens)}")
                print(f"8) Max Tokens (Tief): {self._format_optional_int(deep_tokens)}")
                print("9) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Behavior")
                print(f"1) Language (UI): {language}")
                print(f"2) Model languages: {format_language_list(model_langs)}")
                print(f"3) Auto Chat Boost: {self._flag(auto_boost)}")
                print(f"4) Reasoning Auto: {self._flag(reasoning_mode == 'auto')}")
                print(f"5) Reasoning Fast: {self._flag(reasoning_mode == 'fast')}")
                print(f"6) Reasoning Deep: {self._flag(reasoning_mode == 'deep')}")
                print(f"7) Max tokens (Fast): {self._format_optional_int(fast_tokens)}")
                print(f"8) Max tokens (Deep): {self._format_optional_int(deep_tokens)}")
                print("9) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                if language == "de":
                    value = input("Sprache (de/en): ").strip()
                else:
                    value = input("Language (de/en): ").strip()
                if value:
                    pending["language"] = normalize_language(value)
            elif choice == "2":
                if language == "de":
                    value = input("Modellsprachen (comma-separated): ").strip()
                else:
                    value = input("Model languages (comma-separated): ").strip()
                if value:
                    pending["model_languages"] = parse_language_list(value)
            elif choice == "3":
                pending["auto_boost"] = not auto_boost
            elif choice == "4":
                pending["reasoning_mode"] = "auto"
            elif choice == "5":
                pending["reasoning_mode"] = "fast"
            elif choice == "6":
                pending["reasoning_mode"] = "deep"
            elif choice == "7":
                if language == "de":
                    value = input("Max tokens fast (leer = auto): ").strip()
                else:
                    value = input("Max tokens fast (empty = auto): ").strip()
                pending["reasoning_max_tokens_fast"] = self._parse_optional_int(value)
            elif choice == "8":
                if language == "de":
                    value = input("Max tokens tief (leer = auto): ").strip()
                else:
                    value = input("Max tokens deep (empty = auto): ").strip()
                pending["reasoning_max_tokens_deep"] = self._parse_optional_int(value)
            elif choice == "9":
                break

    def _run_capability_settings(self, pending: dict) -> None:
        while True:
            language = normalize_language(pending.get("language", "de"))
            orchestrate = bool(pending.get("llm_front_orchestrate", True))
            memory_summary = bool(pending.get("llm_front_store_memory", True))
            tool_calls = max(1, self._safe_int(pending.get("llm_front_tool_max_calls"), 2) or 2)
            history_limit = max(1, self._safe_int(pending.get("llm_front_history_limit"), 12) or 12)

            if language == "de":
                print("")
                print("Faehigkeiten")
                print(f"1) Tool-Calls (Orchestrator): {self._flag(orchestrate)}")
                print(f"2) Memory Summary (LLM-Front): {self._flag(memory_summary)}")
                print(f"3) Tool-Calls max: {tool_calls}")
                print(f"4) History Limit: {history_limit}")
                print("5) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Capabilities")
                print(f"1) Tool calls (Orchestrator): {self._flag(orchestrate)}")
                print(f"2) Memory summary (LLM front): {self._flag(memory_summary)}")
                print(f"3) Tool calls max: {tool_calls}")
                print(f"4) History limit: {history_limit}")
                print("5) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                pending["llm_front_orchestrate"] = not orchestrate
            elif choice == "2":
                pending["llm_front_store_memory"] = not memory_summary
            elif choice == "3":
                value = input("LLM-Front Tool-Calls max: ").strip()
                if value.isdigit():
                    pending["llm_front_tool_max_calls"] = max(1, int(value))
            elif choice == "4":
                value = input("LLM-Front History Limit: ").strip()
                if value.isdigit():
                    pending["llm_front_history_limit"] = max(1, int(value))
            elif choice == "5":
                break

    def _run_feature_settings(self, pending: dict) -> None:
        while True:
            language = normalize_language(pending.get("language", "de"))
            web_search = bool(pending.get("booster_enable_web", True))
            llm_front_enabled = bool(pending.get("llm_front_enabled", False))
            auto_start_llm = bool(pending.get("auto_start_llm_front", True))
            auto_start_mistral = bool(pending.get("auto_start_mistral", False))
            llm_doctor = bool(pending.get("llm_doctor_on_start", True))
            search_provider = str(pending.get("search_provider", "none") or "none").lower()
            searx_url = pending.get("searx_url", "") or "-"

            if language == "de":
                print("")
                print("Features")
                print(f"1) Internet-Suche: {self._flag(web_search)}")
                print(f"2) Search Provider: {search_provider}")
                print(f"3) Searx URL: {searx_url}")
                if llm_front_enabled:
                    print(f"4) LLM-Front auto-start: {self._flag(auto_start_llm)}")
                else:
                    print("4) LLM-Front: deaktiviert (Policy)")
                print(f"5) Mistral auto-start: {self._flag(auto_start_mistral)}")
                print(f"6) LLM Doctor beim Start: {self._flag(llm_doctor)}")
                print("7) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Features")
                print(f"1) Internet search: {self._flag(web_search)}")
                print(f"2) Search provider: {search_provider}")
                print(f"3) Searx URL: {searx_url}")
                if llm_front_enabled:
                    print(f"4) Auto-start LLM front: {self._flag(auto_start_llm)}")
                else:
                    print("4) LLM front: disabled by policy")
                print(f"5) Auto-start Mistral: {self._flag(auto_start_mistral)}")
                print(f"6) LLM doctor on start: {self._flag(llm_doctor)}")
                print("7) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                pending["booster_enable_web"] = not web_search
            elif choice == "2":
                if language == "de":
                    value = input(
                        "Search Provider (none/searxng/duckduckgo/qbittorrent/archie/ftp-auto/ftp/veronica/gopher): "
                    ).strip()
                else:
                    value = input(
                        "Search provider (none/searxng/duckduckgo/qbittorrent/archie/ftp-auto/ftp/veronica/gopher): "
                    ).strip()
                if value:
                    normalized = value.strip().lower()
                    if normalized in _CLI_SEARCH_PROVIDERS:
                        pending["search_provider"] = normalized
                    else:
                        print(
                            "Unknown search provider; value was not changed."
                            if language != "de"
                            else "Unbekannter Search Provider; Wert wurde nicht geaendert."
                        )
            elif choice == "3":
                value = input("Searx URL: ").strip()
                pending["searx_url"] = value
            elif choice == "4":
                if not llm_front_enabled:
                    if language == "de":
                        print("LLM-Front ist deaktiviert (Policy).")
                    else:
                        print("LLM front is disabled by policy.")
                    continue
                pending["auto_start_llm_front"] = not auto_start_llm
            elif choice == "5":
                pending["auto_start_mistral"] = not auto_start_mistral
            elif choice == "6":
                pending["llm_doctor_on_start"] = not llm_doctor
            elif choice == "7":
                break

    def _ensure_run_defaults(self, pending: dict) -> None:
        pending["workflow_defaults"] = get_workflow_defaults(pending)
        pending["pipeline_defaults"] = get_pipeline_defaults(pending)

    def _run_run_settings(self, pending: dict) -> None:
        self._ensure_run_defaults(pending)
        while True:
            language = normalize_language(pending.get("language", "de"))
            if language == "de":
                print("")
                print("Runs/Workflows")
                print("1) Workflow Defaults")
                print("2) Pipeline Defaults")
                print("3) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Runs/Workflows")
                print("1) Workflow defaults")
                print("2) Pipeline defaults")
                print("3) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                self._run_workflow_defaults_settings(pending)
            elif choice == "2":
                self._run_pipeline_defaults_settings(pending)
            elif choice == "3":
                break

    def _run_workflow_defaults_settings(self, pending: dict) -> None:
        self._ensure_run_defaults(pending)
        defaults = dict(pending.get("workflow_defaults") or {})
        while True:
            language = normalize_language(pending.get("language", "de"))
            auto_boost = bool(defaults.get("auto_boost", True))
            use_tools = bool(defaults.get("use_tools", False))
            thinking_mode = str(defaults.get("thinking_mode", "adaptive") or "adaptive").lower()
            if thinking_mode not in {"fast", "adaptive", "deep"}:
                thinking_mode = "adaptive"
            max_tokens = defaults.get("max_thinking_tokens")
            temperature = defaults.get("temperature")

            if language == "de":
                print("")
                print("Workflow Defaults")
                print(f"1) Auto Boost: {self._flag(auto_boost)}")
                print(f"2) Tools erlauben: {self._flag(use_tools)}")
                print(f"3) Thinking Mode: {thinking_mode}")
                print(f"4) Max Tokens: {self._format_optional_int(max_tokens)}")
                print(f"5) Temperatur: {self._format_optional_float(temperature)}")
                print("6) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Workflow Defaults")
                print(f"1) Auto boost: {self._flag(auto_boost)}")
                print(f"2) Allow tools: {self._flag(use_tools)}")
                print(f"3) Thinking mode: {thinking_mode}")
                print(f"4) Max tokens: {self._format_optional_int(max_tokens)}")
                print(f"5) Temperature: {self._format_optional_float(temperature)}")
                print("6) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                defaults["auto_boost"] = not auto_boost
            elif choice == "2":
                defaults["use_tools"] = not use_tools
            elif choice == "3":
                if language == "de":
                    value = input("Thinking Mode (fast/adaptive/deep): ").strip().lower()
                else:
                    value = input("Thinking mode (fast/adaptive/deep): ").strip().lower()
                if value in {"fast", "adaptive", "deep"}:
                    defaults["thinking_mode"] = value
            elif choice == "4":
                if language == "de":
                    value = input("Max Tokens (leer = auto): ").strip()
                else:
                    value = input("Max tokens (empty = auto): ").strip()
                defaults["max_thinking_tokens"] = self._parse_optional_int(value)
            elif choice == "5":
                if language == "de":
                    value = input("Temperatur (leer = auto): ").strip()
                else:
                    value = input("Temperature (empty = auto): ").strip()
                defaults["temperature"] = self._parse_optional_float(value)
            elif choice == "6":
                break

        pending["workflow_defaults"] = defaults

    def _run_pipeline_defaults_settings(self, pending: dict) -> None:
        self._ensure_run_defaults(pending)
        defaults = dict(pending.get("pipeline_defaults") or {})
        while True:
            language = normalize_language(pending.get("language", "de"))
            mode = str(defaults.get("mode", "lite") or "lite").lower()
            if mode not in {"lite", "full"}:
                mode = "lite"
            transcribe = bool(defaults.get("transcribe", False))
            transcribe_engine = str(defaults.get("transcribe_engine", "auto") or "auto").lower()
            transcribe_auto_lang = bool(defaults.get("transcribe_auto_language", False))
            transcribe_lang = defaults.get("transcribe_language") or ""
            transcribe_ocr = bool(defaults.get("transcribe_ocr_pdf", False))
            transcribe_ocr_lang = defaults.get("transcribe_ocr_lang", "eng") or "eng"
            quality = bool(defaults.get("quality", True))
            quality_min = defaults.get("quality_min_chars", 200)
            quality_max = defaults.get("quality_max_chars", 4000)
            quality_lang = defaults.get("quality_lang") or ""
            quality_keywords_from_dataset = bool(defaults.get("quality_keywords_from_dataset", False))
            quality_keyword_field = defaults.get("quality_keyword_field") or "keywords"
            quality_keyword_min_hits = defaults.get("quality_keyword_min_hits", 1)
            evaluate = bool(defaults.get("evaluate", False))
            eval_max = defaults.get("eval_max_records")
            train_stub = bool(defaults.get("train_stub", True))
            train_engine = str(defaults.get("train_engine", "auto") or "auto").lower()
            teach_llm = bool(defaults.get("teach_llm", False))
            teach_thinking = str(defaults.get("teach_llm_thinking_mode", "fast") or "fast").lower()
            if teach_thinking not in {"fast", "adaptive", "deep"}:
                teach_thinking = "fast"
            teach_boost = str(defaults.get("teach_llm_boost_mode", "auto") or "auto").lower()
            if teach_boost not in {"off", "safe", "full", "auto"}:
                teach_boost = "auto"
            teach_max = defaults.get("teach_llm_max_tokens")
            rkc = bool(defaults.get("rkc", False))
            curriculum = bool(defaults.get("curriculum", True))
            performance_preset = str(defaults.get("performance_preset", "auto") or "auto").lower()
            if performance_preset not in {"balanced", "max-performance", "auto"}:
                performance_preset = "auto"
            performance_threshold = defaults.get("performance_large_run_threshold", 200)
            progressive = bool(defaults.get("progressive_enabled", True))
            pipeline_source = str(defaults.get("pipeline_source") or "").strip()

            if language == "de":
                print("")
                print("Pipeline Defaults")
                print(f"1) Mode: {mode}")
                print(f"2) Transcribe: {self._flag(transcribe)}")
                print(f"3) Transcribe Engine: {transcribe_engine}")
                print(f"4) Auto Language: {self._flag(transcribe_auto_lang)}")
                print(f"5) Transcribe Language: {self._format_optional_str(transcribe_lang)}")
                print(f"6) OCR PDFs: {self._flag(transcribe_ocr)}")
                print(f"7) OCR Language: {transcribe_ocr_lang}")
                print(f"8) Quality Gate: {self._flag(quality)}")
                print(f"9) Quality Min Chars: {quality_min}")
                print(f"10) Quality Max Chars: {quality_max}")
                print(f"11) Quality Lang: {self._format_optional_str(quality_lang)}")
                print(f"12) Evaluate: {self._flag(evaluate)}")
                print(f"13) Eval Max Records: {self._format_optional_int(eval_max)}")
                print(f"14) Train Stub: {self._flag(train_stub)}")
                print(f"15) Train Engine: {train_engine}")
                print(f"16) Teach LLM: {self._flag(teach_llm)}")
                print(f"17) Teach Thinking Mode: {teach_thinking}")
                print(f"18) Teach Boost Mode: {teach_boost}")
                print(f"19) Teach Max Tokens: {self._format_optional_int(teach_max)}")
                print(f"20) RKC Gate: {self._flag(rkc)}")
                print(f"21) Curriculum: {self._flag(curriculum)}")
                print(f"22) Performance Preset: {performance_preset}")
                print(f"23) Large Run Threshold: {self._format_optional_int(performance_threshold)}")
                print(f"24) Progressive Modus: {self._flag(progressive)}")
                print(f"25) Quality Keywords (Dataset): {self._flag(quality_keywords_from_dataset)}")
                print(f"26) Quality Keyword Field: {quality_keyword_field}")
                print(f"27) Quality Keyword Min Hits: {self._format_optional_int(quality_keyword_min_hits)}")
                print(f"28) Pipeline Quelle: {self._format_optional_str(pipeline_source)}")
                print("29) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Pipeline Defaults")
                print(f"1) Mode: {mode}")
                print(f"2) Transcribe: {self._flag(transcribe)}")
                print(f"3) Transcribe engine: {transcribe_engine}")
                print(f"4) Auto language: {self._flag(transcribe_auto_lang)}")
                print(f"5) Transcribe language: {self._format_optional_str(transcribe_lang)}")
                print(f"6) OCR PDFs: {self._flag(transcribe_ocr)}")
                print(f"7) OCR language: {transcribe_ocr_lang}")
                print(f"8) Quality gate: {self._flag(quality)}")
                print(f"9) Quality min chars: {quality_min}")
                print(f"10) Quality max chars: {quality_max}")
                print(f"11) Quality lang: {self._format_optional_str(quality_lang)}")
                print(f"12) Evaluate: {self._flag(evaluate)}")
                print(f"13) Eval max records: {self._format_optional_int(eval_max)}")
                print(f"14) Train stub: {self._flag(train_stub)}")
                print(f"15) Train engine: {train_engine}")
                print(f"16) Teach LLM: {self._flag(teach_llm)}")
                print(f"17) Teach thinking mode: {teach_thinking}")
                print(f"18) Teach boost mode: {teach_boost}")
                print(f"19) Teach max tokens: {self._format_optional_int(teach_max)}")
                print(f"20) RKC gate: {self._flag(rkc)}")
                print(f"21) Curriculum: {self._flag(curriculum)}")
                print(f"22) Performance preset: {performance_preset}")
                print(f"23) Large run threshold: {self._format_optional_int(performance_threshold)}")
                print(f"24) Progressive mode: {self._flag(progressive)}")
                print(f"25) Quality keywords (dataset): {self._flag(quality_keywords_from_dataset)}")
                print(f"26) Quality keyword field: {quality_keyword_field}")
                print(f"27) Quality keyword min hits: {self._format_optional_int(quality_keyword_min_hits)}")
                print(f"28) Pipeline source: {self._format_optional_str(pipeline_source)}")
                print("29) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                defaults["mode"] = "full" if mode == "lite" else "lite"
            elif choice == "2":
                defaults["transcribe"] = not transcribe
            elif choice == "3":
                value = input("Transcribe engine (auto/whisper/faster-whisper/vosk): ").strip().lower()
                if value in {"auto", "whisper", "faster-whisper", "vosk"}:
                    defaults["transcribe_engine"] = value
            elif choice == "4":
                defaults["transcribe_auto_language"] = not transcribe_auto_lang
            elif choice == "5":
                value = input("Transcribe language (empty = auto): ").strip()
                defaults["transcribe_language"] = value
            elif choice == "6":
                defaults["transcribe_ocr_pdf"] = not transcribe_ocr
            elif choice == "7":
                value = input("OCR language (e.g. eng/deu): ").strip()
                if value:
                    defaults["transcribe_ocr_lang"] = value
            elif choice == "8":
                defaults["quality"] = not quality
            elif choice == "9":
                value = input("Quality min chars: ").strip()
                if value.isdigit():
                    defaults["quality_min_chars"] = int(value)
            elif choice == "10":
                value = input("Quality max chars: ").strip()
                if value.isdigit():
                    defaults["quality_max_chars"] = int(value)
            elif choice == "11":
                value = input("Quality lang (empty = auto): ").strip()
                defaults["quality_lang"] = value
            elif choice == "12":
                defaults["evaluate"] = not evaluate
            elif choice == "13":
                value = input("Eval max records (empty = auto): ").strip()
                defaults["eval_max_records"] = self._parse_optional_int(value)
            elif choice == "14":
                defaults["train_stub"] = not train_stub
            elif choice == "15":
                value = input("Train engine (auto/stub/unsloth/transformers/nemo): ").strip().lower()
                if value in {"auto", "stub", "unsloth", "transformers", "nemo"}:
                    defaults["train_engine"] = value
            elif choice == "16":
                defaults["teach_llm"] = not teach_llm
            elif choice == "17":
                value = input("Teach thinking mode (fast/adaptive/deep): ").strip().lower()
                if value in {"fast", "adaptive", "deep"}:
                    defaults["teach_llm_thinking_mode"] = value
            elif choice == "18":
                value = input("Teach boost mode (off/safe/full/auto): ").strip().lower()
                if value in {"off", "safe", "full", "auto"}:
                    defaults["teach_llm_boost_mode"] = value
            elif choice == "19":
                value = input("Teach max tokens (empty = auto): ").strip()
                defaults["teach_llm_max_tokens"] = self._parse_optional_int(value)
            elif choice == "20":
                defaults["rkc"] = not rkc
            elif choice == "21":
                defaults["curriculum"] = not curriculum
            elif choice == "22":
                value = input("Performance preset (balanced/max-performance/auto): ").strip().lower()
                if value in {"balanced", "max-performance", "auto"}:
                    defaults["performance_preset"] = value
            elif choice == "23":
                value = input("Large run threshold (empty = 200): ").strip()
                if value == "":
                    defaults["performance_large_run_threshold"] = 200
                elif value.isdigit():
                    defaults["performance_large_run_threshold"] = int(value)
            elif choice == "24":
                defaults["progressive_enabled"] = not progressive
            elif choice == "25":
                defaults["quality_keywords_from_dataset"] = not quality_keywords_from_dataset
            elif choice == "26":
                value = input("Quality keyword field (empty = keywords): ").strip()
                defaults["quality_keyword_field"] = value or "keywords"
            elif choice == "27":
                value = input("Quality keyword min hits (empty = 1): ").strip()
                parsed = self._parse_optional_int(value)
                defaults["quality_keyword_min_hits"] = 1 if parsed is None else parsed
            elif choice == "28":
                value = input("Pipeline source (empty = none): ").strip()
                defaults["pipeline_source"] = value
            elif choice == "29":
                break

        pending["pipeline_defaults"] = defaults

    def _run_advanced_settings(self, pending: dict) -> None:
        while True:
            language = normalize_language(pending.get("language", "de"))
            if language == "de":
                print("")
                print("Erweiterte Optionen")
                print(f"1) Auto Boost Antwort via LLM: {self._flag(bool(pending.get('auto_boost_llm_answer', False)))}")
                print(f"2) Auto Boost Prompt anzeigen: {self._flag(bool(pending.get('auto_boost_show_prompt', True)))}")
                print(f"3) Auto Boost Warnungen anzeigen: {self._flag(bool(pending.get('auto_boost_show_warnings', True)))}")
                print(f"4) Mistral nach Help anbieten: {self._flag(bool(pending.get('offer_mistral_on_help', True)))}")
                print(f"5) CLI Summary anzeigen: {self._flag(bool(pending.get('cli_show_summary', True)))}")
                print(f"6) CLI JSON anzeigen: {self._flag(bool(pending.get('cli_show_json', True)))}")
                print(f"7) Booster Systeminfo: {self._flag(bool(pending.get('booster_enable_system', True)))}")
                print(f"8) Booster Command-Versionen: {self._flag(bool(pending.get('booster_enable_commands', True)))}")
                print(f"9) Booster Git-Info: {self._flag(bool(pending.get('booster_enable_git', True)))}")
                print(f"10) Booster Python-Packages: {self._flag(bool(pending.get('booster_enable_python_packages', False)))}")
                print(f"11) Booster RKC-Reports: {self._flag(bool(pending.get('booster_enable_rkc_artifacts', True)))}")
                print(f"12) RKC Report Limit: {pending.get('booster_rkc_artifact_limit', 3)}")
                print(f"13) RKC Result Limit: {pending.get('booster_rkc_result_limit', 5)}")
                print(f"14) Wizard Hilfe-Texte: {self._flag(bool(pending.get('wizard_show_help', True)))}")
                print(f"15) Wizard Empfehlungen: {self._flag(bool(pending.get('wizard_recommend', True)))}")
                print(f"16) Search Max Results: {pending.get('search_max_results', 5)}")
                print(f"17) Access Guard (Internet): {self._flag(bool(pending.get('access_guard_enabled', True)))}")
                print("18) Network Policy")
                print("19) LLM KB Profil")
                print("20) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Advanced options")
                print(f"1) Auto Boost answer via LLM: {self._flag(bool(pending.get('auto_boost_llm_answer', False)))}")
                print(f"2) Show Auto Boost prompt: {self._flag(bool(pending.get('auto_boost_show_prompt', True)))}")
                print(f"3) Show Auto Boost warnings: {self._flag(bool(pending.get('auto_boost_show_warnings', True)))}")
                print(f"4) Offer Mistral after help: {self._flag(bool(pending.get('offer_mistral_on_help', True)))}")
                print(f"5) Show CLI summary: {self._flag(bool(pending.get('cli_show_summary', True)))}")
                print(f"6) Show CLI JSON: {self._flag(bool(pending.get('cli_show_json', True)))}")
                print(f"7) Booster system info: {self._flag(bool(pending.get('booster_enable_system', True)))}")
                print(f"8) Booster command versions: {self._flag(bool(pending.get('booster_enable_commands', True)))}")
                print(f"9) Booster git info: {self._flag(bool(pending.get('booster_enable_git', True)))}")
                print(f"10) Booster python packages: {self._flag(bool(pending.get('booster_enable_python_packages', False)))}")
                print(f"11) Booster RKC reports: {self._flag(bool(pending.get('booster_enable_rkc_artifacts', True)))}")
                print(f"12) RKC report limit: {pending.get('booster_rkc_artifact_limit', 3)}")
                print(f"13) RKC result limit: {pending.get('booster_rkc_result_limit', 5)}")
                print(f"14) Wizard help texts: {self._flag(bool(pending.get('wizard_show_help', True)))}")
                print(f"15) Wizard recommendations: {self._flag(bool(pending.get('wizard_recommend', True)))}")
                print(f"16) Search max results: {pending.get('search_max_results', 5)}")
                print(f"17) Access guard (internet): {self._flag(bool(pending.get('access_guard_enabled', True)))}")
                print("18) Network policy")
                print("19) LLM KB profile")
                print("20) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                pending["auto_boost_llm_answer"] = not bool(pending.get("auto_boost_llm_answer", False))
            elif choice == "2":
                pending["auto_boost_show_prompt"] = not bool(pending.get("auto_boost_show_prompt", True))
            elif choice == "3":
                pending["auto_boost_show_warnings"] = not bool(pending.get("auto_boost_show_warnings", True))
            elif choice == "4":
                pending["offer_mistral_on_help"] = not bool(pending.get("offer_mistral_on_help", True))
            elif choice == "5":
                pending["cli_show_summary"] = not bool(pending.get("cli_show_summary", True))
            elif choice == "6":
                pending["cli_show_json"] = not bool(pending.get("cli_show_json", True))
            elif choice == "7":
                pending["booster_enable_system"] = not bool(pending.get("booster_enable_system", True))
            elif choice == "8":
                pending["booster_enable_commands"] = not bool(pending.get("booster_enable_commands", True))
            elif choice == "9":
                pending["booster_enable_git"] = not bool(pending.get("booster_enable_git", True))
            elif choice == "10":
                pending["booster_enable_python_packages"] = not bool(
                    pending.get("booster_enable_python_packages", False)
                )
            elif choice == "11":
                pending["booster_enable_rkc_artifacts"] = not bool(
                    pending.get("booster_enable_rkc_artifacts", True)
                )
            elif choice == "12":
                value = input("RKC report limit: ").strip()
                if value.isdigit():
                    pending["booster_rkc_artifact_limit"] = int(value)
            elif choice == "13":
                value = input("RKC result limit: ").strip()
                if value.isdigit():
                    pending["booster_rkc_result_limit"] = int(value)
            elif choice == "14":
                pending["wizard_show_help"] = not bool(pending.get("wizard_show_help", True))
            elif choice == "15":
                pending["wizard_recommend"] = not bool(pending.get("wizard_recommend", True))
            elif choice == "16":
                value = input("Search max results: ").strip()
                if value.isdigit():
                    pending["search_max_results"] = int(value)
            elif choice == "17":
                pending["access_guard_enabled"] = not bool(pending.get("access_guard_enabled", True))
            elif choice == "18":
                self._run_network_policy_settings(pending)
            elif choice == "19":
                self._run_kb_profile_settings(pending)
            elif choice == "20":
                break

    def _run_network_policy_settings(self, pending: dict) -> None:
        policy = dict(pending.get("network_policy") or {})
        profile = str(pending.get("network_policy_profile") or "custom").strip().lower()
        while True:
            language = normalize_language(pending.get("language", "de"))
            allow_http = bool(policy.get("allow_http", False))
            allow_https = bool(policy.get("allow_https", True))
            allow_ftp = bool(policy.get("allow_ftp", False))
            allow_gopher = bool(policy.get("allow_gopher", False))
            allow_localhost = bool(policy.get("allow_localhost", False))
            allow_private = bool(policy.get("allow_private", False))
            allow_hosts = self._format_list(policy.get("allow_hosts"))
            deny_hosts = self._format_list(policy.get("deny_hosts"))
            allow_ports = self._format_list(policy.get("allow_ports"))
            deny_ports = self._format_list(policy.get("deny_ports"))
            log_blocked = bool(policy.get("log_blocked", True))
            log_allowed = bool(policy.get("log_allowed", False))

            if language == "de":
                print("")
                print("Network Policy")
                print(f"1) Profil: {profile}")
                print(f"2) HTTP erlauben: {self._flag(allow_http)}")
                print(f"3) HTTPS erlauben: {self._flag(allow_https)}")
                print(f"4) FTP erlauben: {self._flag(allow_ftp)}")
                print(f"5) Gopher erlauben: {self._flag(allow_gopher)}")
                print(f"6) Localhost erlauben: {self._flag(allow_localhost)}")
                print(f"7) Private Netze erlauben: {self._flag(allow_private)}")
                print(f"8) Allow Hosts: {allow_hosts}")
                print(f"9) Deny Hosts: {deny_hosts}")
                print(f"10) Allow Ports: {allow_ports}")
                print(f"11) Deny Ports: {deny_ports}")
                print(f"12) Block-Logs: {self._flag(log_blocked)}")
                print(f"13) Allow-Logs: {self._flag(log_allowed)}")
                print("14) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("Network policy")
                print(f"1) Profile: {profile}")
                print(f"2) Allow HTTP: {self._flag(allow_http)}")
                print(f"3) Allow HTTPS: {self._flag(allow_https)}")
                print(f"4) Allow FTP: {self._flag(allow_ftp)}")
                print(f"5) Allow Gopher: {self._flag(allow_gopher)}")
                print(f"6) Allow localhost: {self._flag(allow_localhost)}")
                print(f"7) Allow private networks: {self._flag(allow_private)}")
                print(f"8) Allow hosts: {allow_hosts}")
                print(f"9) Deny hosts: {deny_hosts}")
                print(f"10) Allow ports: {allow_ports}")
                print(f"11) Deny ports: {deny_ports}")
                print(f"12) Log blocked: {self._flag(log_blocked)}")
                print(f"13) Log allowed: {self._flag(log_allowed)}")
                print("14) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                if language == "de":
                    value = input("Profil (custom/local-only/open-web/locked): ").strip().lower()
                else:
                    value = input("Profile (custom/local-only/open-web/locked): ").strip().lower()
                if value in _CLI_NETWORK_POLICY_PROFILES:
                    profile = value
                elif value:
                    print(
                        "Unknown network policy profile; value was not changed."
                        if language != "de"
                        else "Unbekanntes Network-Policy-Profil; Wert wurde nicht geaendert."
                    )
            elif choice == "2":
                policy["allow_http"] = not allow_http
            elif choice == "3":
                policy["allow_https"] = not allow_https
            elif choice == "4":
                policy["allow_ftp"] = not allow_ftp
            elif choice == "5":
                policy["allow_gopher"] = not allow_gopher
            elif choice == "6":
                policy["allow_localhost"] = not allow_localhost
            elif choice == "7":
                policy["allow_private"] = not allow_private
            elif choice == "8":
                value = input("Allow hosts (comma-separated): ").strip()
                policy["allow_hosts"] = self._parse_str_list(value)
            elif choice == "9":
                value = input("Deny hosts (comma-separated): ").strip()
                policy["deny_hosts"] = self._parse_str_list(value)
            elif choice == "10":
                value = input("Allow ports (comma-separated): ").strip()
                policy["allow_ports"] = self._parse_int_list(value)
            elif choice == "11":
                value = input("Deny ports (comma-separated): ").strip()
                policy["deny_ports"] = self._parse_int_list(value)
            elif choice == "12":
                policy["log_blocked"] = not log_blocked
            elif choice == "13":
                policy["log_allowed"] = not log_allowed
            elif choice == "14":
                break

        pending["network_policy"] = policy
        pending["network_policy_profile"] = profile

    def _run_kb_profile_settings(self, pending: dict) -> None:
        while True:
            language = normalize_language(pending.get("language", "de"))
            profile = str(pending.get("llm_interface_kb_profile") or "docs").strip().lower()
            docs_path = self._format_optional_str(pending.get("llm_interface_kb_path_docs"))
            code_path = self._format_optional_str(pending.get("llm_interface_kb_path_code"))
            custom_path = self._format_optional_str(pending.get("llm_interface_kb_path"))

            if language == "de":
                print("")
                print("LLM KB Profil")
                print(f"1) Profil: {profile}")
                print(f"2) Docs KB Pfad: {docs_path}")
                print(f"3) Code KB Pfad: {code_path}")
                print(f"4) Custom KB Pfad: {custom_path}")
                print("5) Zurueck")
                choice = input("> ").strip()
            else:
                print("")
                print("LLM KB profile")
                print(f"1) Profile: {profile}")
                print(f"2) Docs KB path: {docs_path}")
                print(f"3) Code KB path: {code_path}")
                print(f"4) Custom KB path: {custom_path}")
                print("5) Back")
                choice = input("> ").strip()

            if not choice:
                continue
            if choice in {"q", "quit", "exit"}:
                break
            if choice == "1":
                value = input("Profile (docs/code/custom): ").strip().lower()
                if value in _CLI_KB_PROFILES:
                    pending["llm_interface_kb_profile"] = value
                elif value:
                    print(
                        "Unknown KB profile; value was not changed."
                        if language != "de"
                        else "Unbekanntes KB-Profil; Wert wurde nicht geaendert."
                    )
            elif choice == "2":
                value = input("Docs KB path: ").strip()
                if value:
                    pending["llm_interface_kb_path_docs"] = value
            elif choice == "3":
                value = input("Code KB path: ").strip()
                if value:
                    pending["llm_interface_kb_path_code"] = value
            elif choice == "4":
                value = input("Custom KB path: ").strip()
                if value:
                    pending["llm_interface_kb_path"] = value
            elif choice == "5":
                break

    @staticmethod
    def _parse_optional_int(value: str) -> Optional[int]:
        if not value:
            return None
        if value.isdigit():
            return max(1, int(value))
        return None

    @staticmethod
    def _safe_int(value: object, default: Optional[int]) -> Optional[int]:
        """Parse persisted integers without letting corrupt state crash the CLI."""

        if isinstance(value, bool) or value is None:
            return default
        if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
            return default
        if isinstance(value, str) and not value.strip():
            return default
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return default

    @staticmethod
    def _parse_optional_float(value: str) -> Optional[float]:
        if not value:
            return None
        try:
            parsed = float(value)
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None

    @staticmethod
    def _format_list(value: object) -> str:
        if not value:
            return "-"
        if isinstance(value, list):
            return ", ".join(str(item) for item in value if str(item))
        return str(value)

    @staticmethod
    def _parse_str_list(text: str) -> List[str]:
        return [item.strip() for item in text.split(",") if item.strip()]

    @staticmethod
    def _parse_int_list(text: str) -> List[int]:
        values: List[int] = []
        for item in text.split(","):
            item = item.strip()
            if not item:
                continue
            if item.isdigit():
                values.append(int(item))
        return values

    def _run_llm_front(self) -> Optional[str]:
        if not self._get_setting("llm_front_enabled"):
            if self._ui_language() == "de":
                print("LLM-Front ist deaktiviert (Policy).")
            else:
                print("LLM front is disabled by policy.")
            return None
        llm = self._get_primary_llm()
        if llm is None:
            if self._ui_language() == "de":
                print("LLM ist nicht konfiguriert. Setze config.llm.provider zuerst.")
            else:
                print("LLM is not configured. Set config.llm.provider first.")
            return None

        session = LLMFrontSession(
            llm,
            settings=self.settings,
            language=self._ui_language(),
            source_root=Path(".").resolve(),
            memory_manager=self.core.memory_manager,
            on_show_help=self._show_help_overview,
            on_open_settings=self._run_settings_menu,
            on_print_boost=self._print_boost_summary,
            on_shutdown=self._request_shutdown,
        )
        try:
            return session.run()
        except EOFError:
            print("\nLLM front input closed.")
            return "quit"
        except KeyboardInterrupt:
            print("\nLLM front interrupted.")
            return "quit"

    def _run_mistral_assist(self) -> bool:
        config = self.core.config
        if config.llm.provider == "none":
            if self._ui_language() == "de":
                print("LLM ist nicht konfiguriert. Setze config.llm.provider zuerst.")
            else:
                print("LLM is not configured. Set config.llm.provider first.")
            return False

        llm = self._get_primary_llm()
        if llm is None:
            return False

        runner = LLMToolRunner(llm)
        if self._ui_language() == "de":
            print("Mistral Copilot aktiv. Tippe 'back' oder 'quit_llm' fuer Zurueck, 'quit' fuer Shutdown.")
        else:
            print("Mistral Copilot active. Type 'back' or 'quit_llm' to return, 'quit' to shut down.")

        while True:
            try:
                prompt = input("mistral> ").strip()
            except EOFError:
                break
            except KeyboardInterrupt:
                print("\nMistral submenu interrupted.")
                break
            if not prompt:
                continue
            if prompt.lower() in {"back", "quit_llm", "quit-llm", "exit_llm"}:
                break
            if prompt.lower() in {"exit", "quit"}:
                if self._request_shutdown():
                    return True
                continue
            command_hint = self._mistral_command_hints()
            system_hint = (
                "You are a copilot for Chappie. Explain clearly, propose commands, "
                "but do not execute actions. Keep output short and structured.\n\n"
                f"{command_hint}"
            )
            instruction = f"{system_hint}\n\nUser:\n{prompt}"
            response = runner.run(instruction, use_tools=False)
            print(response)
        return False

    def _mistral_command_hints(self) -> str:
        if self._ui_language() == "de":
            return "\n".join(
                [
                    "Kurzbefehle: A=Analyse, B=Workflow, C=Pipeline, D=Memory,",
                    "E=Artefakte, F=Assistant, R=Harvest, G=Builder, H=Settings,",
                    "J=Docs, N=KB Refresh, O=Connectors, P=Preset, T=Todo.",
                    "Commands: pipeline-builder, workflow-builder, connectors, todo, tasks, task attach <id>,",
                    "task stop <id>, skip_step, continue, kb.",
                    "Wenn du eine Aktion vorschlaegst: schreibe eine Zeile",
                    "mit CMD: <befehl>.",
                ]
            )
        return "\n".join(
            [
                "Shortcuts: A=Analyze, B=Workflow, C=Pipeline, D=Memory,",
                "E=Artifacts, F=Assistant, R=Harvest, G=Builder, H=Settings,",
                "J=Docs, N=KB Refresh, O=Connectors, P=Preset, T=Todo.",
                "Commands: pipeline-builder, workflow-builder, connectors, todo, tasks, task attach <id>,",
                "task stop <id>, skip_step, continue, kb.",
                "When proposing an action, add a line:",
                "CMD: <command>.",
            ]
        )

    def _request_shutdown(self) -> bool:
        if self._shutdown_requested:
            return True
        if sys.stdin.isatty():
            if self._ui_language() == "de":
                prompt = "Chappie wirklich beenden? [y/N]: "
            else:
                prompt = "Really quit Chappie? [y/N]: "
            try:
                answer = input(prompt).strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\nShutdown cancelled.")
                return False
            if answer not in {"y", "yes"}:
                return False
        self._run_shutdown_sequence()
        self._shutdown_requested = True
        return True

    def _run_shutdown_sequence(self) -> None:
        language = self._ui_language()
        if language == "de":
            print("[Shutdown] Starte Shutdown-Sequence.")
        else:
            print("[Shutdown] Starting shutdown sequence.")

        steps = [
            {
                "label": "Execution",
                "start_de": "Letzter Task wird abgeschlossen und gespeichert...",
                "start_en": "Finalizing last task and saving state...",
                "success_de": "Erfolgreich beendet.",
                "success_en": "Shut down successfully.",
                "func": self._shutdown_execution_stage,
            },
            {
                "label": "Artifacts",
                "start_de": "Artefakte werden gesichert...",
                "start_en": "Securing artifacts...",
                "success_de": "Erfolgreich beendet.",
                "success_en": "Shut down successfully.",
                "func": self._shutdown_artifacts_stage,
            },
            {
                "label": "Memory",
                "start_de": "Memory wird gespeichert...",
                "start_en": "Saving memory snapshot...",
                "success_de": "Erfolgreich beendet.",
                "success_en": "Shut down successfully.",
                "func": self._shutdown_memory_stage,
            },
            {
                "label": "Core",
                "start_de": "Module werden beendet...",
                "start_en": "Stopping modules...",
                "success_de": "Erfolgreich beendet.",
                "success_en": "Shut down successfully.",
                "func": self._shutdown_core_stage,
            },
        ]

        for step in steps:
            label = step["label"]
            if language == "de":
                print(f"[Shutdown] {label}: {step['start_de']}")
            else:
                print(f"[Shutdown] {label}: {step['start_en']}")
            try:
                detail = step["func"]()
                if detail:
                    print(f"[Shutdown] {label}: {detail}")
                if language == "de":
                    print(f"[Shutdown] {label}: {step['success_de']}")
                else:
                    print(f"[Shutdown] {label}: {step['success_en']}")
            except Exception as exc:
                if language == "de":
                    print(f"[Shutdown] {label}: FEHLER - {exc}")
                else:
                    print(f"[Shutdown] {label}: ERROR - {exc}")

        record_shutdown(reason="user_quit", status="ok")
        resume_entry = get_resume_entry()
        if language == "de":
            print("[Shutdown] Chappie wurde erfolgreich beendet.")
            if resume_entry and resume_entry.get("pending"):
                print("[Shutdown] Fortsetzen: python scripts/run_chappie_continue.py")
            else:
                print("[Shutdown] Fortsetzen (falls noetig): python scripts/run_chappie_continue.py")
        else:
            print("[Shutdown] Chappie shut down successfully.")
            if resume_entry and resume_entry.get("pending"):
                print("[Shutdown] Resume: python scripts/run_chappie_continue.py")
            else:
                print("[Shutdown] Resume (if needed): python scripts/run_chappie_continue.py")

    def _offer_resume(self) -> None:
        if not sys.stdin.isatty():
            return
        entry = get_resume_entry()
        if not entry or not entry.get("pending"):
            return
        if self._ui_language() == "de":
            prompt = "Offenen Lauf fortsetzen? [y/N]: "
        else:
            prompt = "Resume pending run? [y/N]: "
        try:
            answer = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nResume prompt cancelled.")
            return
        if answer in {"y", "yes"}:
            self._run_continue()

    def _run_continue(self) -> None:
        cmd = [sys.executable, str(PROJECT_ROOT / "scripts" / "run_chappie_continue.py")]
        try:
            subprocess.run(cmd, check=False)
        except Exception as exc:
            if self._ui_language() == "de":
                print(f"[Continue] Fehler: {exc}")
            else:
                print(f"[Continue] Error: {exc}")

    def _shutdown_execution_stage(self) -> str:
        count = getattr(self.core.lifecycle, "execution_count", 0)
        if self._ui_language() == "de":
            if count:
                return f"Letzte Ausfuehrung gespeichert (Count: {count})."
            return "Keine offenen Tasks."
        if count:
            return f"Last execution saved (count: {count})."
        return "No open tasks."

    def _shutdown_artifacts_stage(self) -> str:
        if self._ui_language() == "de":
            return "Artefakte bereits persistent."
        return "Artifacts already persisted."

    def _shutdown_memory_stage(self) -> str:
        result = {}
        if hasattr(self.core.memory_manager, "shutdown"):
            result = self.core.memory_manager.shutdown()
        path = result.get("snapshot_path") if isinstance(result, dict) else None
        if path:
            if self._ui_language() == "de":
                return f"Snapshot gespeichert: {path}"
            return f"Snapshot saved: {path}"
        if self._ui_language() == "de":
            return "Memory-Status gesichert."
        return "Memory snapshot completed."

    def _shutdown_core_stage(self) -> str:
        self.core.shutdown()
        if self._ui_language() == "de":
            return "Core beendet."
        return "Core stopped."

    def _run_boost(self, prompt: str) -> None:
        llm = self._get_boost_llm()

        result = run_booster(
            prompt,
            llm=llm,
            settings=self.settings,
            source_root=Path(".").resolve(),
            memory_manager=self.core.memory_manager,
            language=self._ui_language(),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))

    def _run_auto_boost(self, prompt: str) -> bool:
        # Deterministic boost is the default.  Do not load a multi-billion
        # parameter fallback merely to build a context summary when the
        # optional LLM answer is disabled.
        use_llm = bool(self._get_setting("auto_boost_llm_answer"))
        llm = self._get_boost_llm() if use_llm else None
        result = run_booster(
            prompt,
            llm=llm,
            settings=self.settings,
            source_root=Path(".").resolve(),
            memory_manager=self.core.memory_manager,
            language=self._ui_language(),
        )
        self._print_boost_summary(result)

        if self._get_setting("auto_boost_llm_answer"):
            if llm is None:
                if self._ui_language() == "de":
                    print("Auto-Boost LLM-Antwort: LLM nicht konfiguriert.")
                else:
                    print("Auto-boost LLM answer: LLM not configured.")
                return False
            boosted_prompt = (result.get("boosted") or {}).get("boosted_prompt")
            if not boosted_prompt:
                return False
            thinking_mode = resolve_reasoning_mode(self.settings, "boost")
            max_thinking_tokens = resolve_reasoning_max_tokens(self.settings, thinking_mode)
            answer = llm.generate(
                str(boosted_prompt),
                thinking_mode=thinking_mode,
                max_thinking_tokens=max_thinking_tokens,
                temperature=0.2,
            )
            print(answer)
            return True

        return False

    def _print_boost_summary(self, result: dict) -> None:
        boosted = result.get("boosted") or {}
        warnings = boosted.get("warnings") or []
        missing = boosted.get("missing_info") or []
        assumptions = boosted.get("assumptions") or []
        boosted_prompt = boosted.get("boosted_prompt") or ""

        if self._get_setting("auto_boost_show_warnings"):
            if warnings:
                if self._ui_language() == "de":
                    print("[Boost] Warnungen:")
                else:
                    print("[Boost] Warnings:")
                for item in warnings:
                    print(f"- {item}")
        if missing:
            if self._ui_language() == "de":
                print("[Boost] Fehlende Infos:")
            else:
                print("[Boost] Missing info:")
            for item in missing:
                print(f"- {item}")
        if assumptions:
            if self._ui_language() == "de":
                print("[Boost] Annahmen:")
            else:
                print("[Boost] Assumptions:")
            for item in assumptions:
                print(f"- {item}")

        if self._get_setting("auto_boost_show_prompt") and boosted_prompt:
            if self._ui_language() == "de":
                print("[Boost] Prompt:")
            else:
                print("[Boost] Prompt:")
            print(boosted_prompt)

    def _get_primary_llm(self) -> Optional[LLMInterface]:
        if self._primary_llm is not None:
            return self._primary_llm
        config = self.core.config
        if config.llm.provider == "none":
            return None
        try:
            self._primary_llm = build_llm(config)
        except Exception as exc:
            if self._ui_language() == "de":
                print(f"LLM konnte nicht geladen werden: {exc}")
            else:
                print(f"Failed to load LLM: {exc}")
            self._primary_llm = None
        return self._primary_llm

    def _get_boost_llm(self) -> Optional[LLMInterface]:
        if self._boost_llm is not None:
            return self._boost_llm

        config = self.core.config
        strategy = str(self.settings.get("boost_llm_strategy", "auto")).lower()
        fallback_id = str(self.settings.get("boost_llm_model_id", "") or "").strip()
        fallback_provider = str(self.settings.get("boost_llm_provider", "transformers")).lower()
        fallback_quant = str(self.settings.get("boost_llm_quantization", config.llm.quantization))
        fallback_max_gpu = self.settings.get("boost_llm_max_gpu_memory_gb")

        fallback_config = None
        if fallback_id and fallback_provider in {"transformers", "llama_cpp"}:
            fallback_llm = config.llm.model_copy(
                update={
                    "provider": fallback_provider,
                    "model_id": fallback_id,
                    "quantization": fallback_quant,
                    "max_gpu_memory_gb": fallback_max_gpu,
                }
            )
            fallback_config = config.model_copy(update={"llm": fallback_llm})

        if strategy == "primary" or not fallback_config:
            self._boost_llm = self._get_primary_llm()
            return self._boost_llm

        if strategy == "fallback":
            self._boost_llm = self._build_llm_from_config(fallback_config)
            return self._boost_llm

        primary = self._get_primary_llm()
        if primary is not None:
            self._boost_llm = primary
            return self._boost_llm
        self._boost_llm = self._build_llm_from_config(fallback_config)
        return self._boost_llm

    def _build_llm_from_config(self, config) -> Optional[LLMInterface]:
        try:
            return build_llm(config)
        except Exception as exc:
            if self._ui_language() == "de":
                print(f"LLM konnte nicht geladen werden: {exc}")
            else:
                print(f"Failed to load LLM: {exc}")
            return None


class CLIInterface(ChappieCLI):
    """
    Public alias for stable imports.
    """
    pass
