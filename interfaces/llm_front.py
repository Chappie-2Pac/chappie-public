from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Callable, Dict, Optional

from chappie_core.settings_store import (
    normalize_language,
    resolve_reasoning_max_tokens,
    resolve_reasoning_mode,
)
from interfaces.gibber_link import build_receiver_prompt, build_sender_prompt, parse_gibber_response
from interfaces.llm_booster import run_booster
from interfaces.llm_interface import LLMInterface
from interfaces.llm_tool_runner import LLMToolRunner
from interfaces.llm_tools import build_default_tool_router


class LLMFrontSession:
    def __init__(
        self,
        llm: LLMInterface,
        *,
        settings: Dict[str, object],
        language: str,
        source_root: Path,
        memory_manager: object,
        on_show_help: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_print_boost: Callable[[dict], None],
        on_shutdown: Callable[[], bool],
    ) -> None:
        self.llm = llm
        self.settings = settings
        self.language = normalize_language(language)
        self.source_root = source_root
        self.memory_manager = memory_manager
        self.on_show_help = on_show_help
        self.on_open_settings = on_open_settings
        self.on_print_boost = on_print_boost
        self.on_shutdown = on_shutdown
        self.gibber_mode = False
        self.orchestrate_mode = bool(settings.get("llm_front_orchestrate", True))
        self.store_memory = bool(settings.get("llm_front_store_memory", True))
        self.history_limit = int(settings.get("llm_front_history_limit", 12) or 12)
        self.tool_max_calls = int(settings.get("llm_front_tool_max_calls", 2) or 2)
        prompt = str(settings.get("llm_front_prompt") or "llm>").strip()
        if not prompt:
            prompt = "llm>"
        if not prompt.endswith(" "):
            prompt = f"{prompt} "
        self.prompt = prompt
        self.thinking_mode = resolve_reasoning_mode(settings, "llm_front")
        self.max_thinking_tokens = resolve_reasoning_max_tokens(settings, self.thinking_mode)
        self.history: list[dict] = []
        self.session_id = str(uuid.uuid4())
        self._tool_router = None

    def run(self) -> str:
        if self.language == "de":
            print(
                "LLM-Front aktiv. Befehle: quit_llm, quit, settings, help, gibber on/off, "
                "gibber talk <prompt>, orchestrate on/off, tools."
            )
        else:
            print(
                "LLM front active. Commands: quit_llm, quit, settings, help, gibber on/off, "
                "gibber talk <prompt>, orchestrate on/off, tools."
            )
        try:
            while True:
                try:
                    prompt = input(self.prompt).strip()
                except EOFError:
                    return "quit"
                if not prompt:
                    continue

                lowered = prompt.lower()
                if lowered in {"quit", "exit", "shutdown"}:
                    if self.on_shutdown():
                        return "shutdown"
                    continue
                if lowered in {"quit_llm", "quit-llm", "exit_llm"}:
                    return "quit"
                if lowered in {"help", "h", "?"}:
                    self.on_show_help()
                    return "help"
                if lowered in {"settings", "prefs", "config"}:
                    self.on_open_settings()
                    continue
                if lowered in {"tools", "tool"}:
                    self._print_tools()
                    continue
                if lowered.startswith("gibber"):
                    handled = self._handle_gibber_command(prompt)
                    if handled:
                        continue
                if lowered.startswith("orchestrate"):
                    handled = self._handle_orchestrate_command(prompt)
                    if handled:
                        continue

                self._record_history("user", prompt)
                result = run_booster(
                    prompt,
                    llm=self.llm,
                    settings=self.settings,
                    source_root=self.source_root,
                    memory_manager=self.memory_manager,
                    language=self.language,
                )
                self.on_print_boost(result)

                boosted_prompt = (result.get("boosted") or {}).get("boosted_prompt")
                if not boosted_prompt:
                    continue
                response = self._generate_response(str(boosted_prompt))
                if response is None:
                    continue
                self._record_history("assistant", response)
                print(response)
        finally:
            self._maybe_store_summary()

    def _generate_response(self, boosted_prompt: str) -> Optional[str]:
        if self.gibber_mode:
            sender_prompt = build_sender_prompt(boosted_prompt, self.language)
            response = self._llm_generate(sender_prompt)
            token, payload, human = parse_gibber_response(response)
            if token:
                print(f"[GIBBER] {token}")
            if payload and self.language == "de":
                print("[GIBBER-DECODE]")
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            elif payload:
                print("[GIBBER-DECODE]")
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            return human
        if self.orchestrate_mode:
            return self._generate_orchestrated(boosted_prompt)
        return self._llm_generate(boosted_prompt)

    def _handle_gibber_command(self, prompt: str) -> bool:
        lowered = prompt.lower().strip()
        if lowered in {"gibber on", "gibber enable"}:
            self.gibber_mode = True
            return True
        if lowered in {"gibber off", "gibber disable"}:
            self.gibber_mode = False
            return True
        if lowered.startswith("gibber talk "):
            task = prompt.split("gibber talk", 1)[1].strip()
            if task:
                self._gibber_exchange(task)
            return True
        return False

    def _handle_orchestrate_command(self, prompt: str) -> bool:
        lowered = prompt.lower().strip()
        if lowered in {"orchestrate on", "orchestrate enable"}:
            self.orchestrate_mode = True
            if self.language == "de":
                print("Orchestrator aktiviert (Tool-Calls mit Bestaetigung).")
            else:
                print("Orchestrator enabled (tool calls with confirmation).")
            return True
        if lowered in {"orchestrate off", "orchestrate disable"}:
            self.orchestrate_mode = False
            if self.language == "de":
                print("Orchestrator deaktiviert.")
            else:
                print("Orchestrator disabled.")
            return True
        return False

    def _print_tools(self) -> None:
        router = self._get_tool_router()
        tools = [spec["name"] for spec in router.schemas()]
        if self.language == "de":
            print("[Tools] Verfuegbar:")
        else:
            print("[Tools] Available:")
        for name in tools:
            print(f"- {name}")

    def _gibber_exchange(self, prompt: str) -> None:
        result = run_booster(
            prompt,
            llm=self.llm,
            settings=self.settings,
            source_root=self.source_root,
            memory_manager=self.memory_manager,
            language=self.language,
        )
        boosted_prompt = (result.get("boosted") or {}).get("boosted_prompt") or prompt
        sender_prompt = build_sender_prompt(str(boosted_prompt), self.language)
        response = self._llm_generate(sender_prompt)
        token, payload, human = parse_gibber_response(response)
        print(human)
        if payload:
            receiver_prompt = build_receiver_prompt(payload, self.language)
            decoded = self._llm_generate(receiver_prompt)
            print(decoded)

    def _get_tool_router(self):
        if self._tool_router is None:
            self._tool_router = build_default_tool_router(
                source_root=self.source_root,
                memory_manager=self.memory_manager,
                pipeline_root=Path("storage") / "pipelines",
                artifacts_root=Path("storage") / "artifacts",
            )
        return self._tool_router

    def _generate_orchestrated(self, boosted_prompt: str) -> str:
        router = self._get_tool_router()
        tool_history: list[dict] = []
        max_calls = max(1, self.tool_max_calls)

        for _ in range(max_calls):
            if tool_history:
                prompt = LLMToolRunner.build_tool_followup_history(
                    boosted_prompt,
                    "",
                    tool_history,
                    router.schemas(),
                )
            else:
                prompt = LLMToolRunner.build_tool_prompt(boosted_prompt, "", router.schemas())
            response = self._llm_generate(prompt)
            payload = LLMToolRunner.extract_json(response)
            if payload is None:
                return response.strip()
            if "final" in payload:
                return str(payload["final"]).strip()
            if "tool" in payload:
                tool_name = str(payload.get("tool"))
                args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
                self._print_tool_call(tool_name, args)
                if not self._confirm_tool_call(tool_name):
                    notice = (
                        "User declined tool call. Use existing tool history only."
                        if self.language != "de"
                        else "Nutzer hat Tool-Aufruf abgelehnt. Nutze nur bestehende Tool-History."
                    )
                    return self._final_from_history(boosted_prompt, tool_history, notice=notice)
                try:
                    result = router.call(tool_name, args)
                except Exception as exc:
                    result = {"error": str(exc)}
                tool_history.append({"tool": tool_name, "args": args, "result": result})
                continue
            return response.strip()

        return self._final_from_history(boosted_prompt, tool_history)

    def _print_tool_call(self, tool_name: str, args: dict) -> None:
        if self.language == "de":
            print(f"[Orchestrator] Tool-Aufruf vorgeschlagen: {tool_name}")
        else:
            print(f"[Orchestrator] Proposed tool call: {tool_name}")
        if args:
            print(json.dumps(args, ensure_ascii=False, indent=2))

    def _confirm_tool_call(self, tool_name: str) -> bool:
        if self.language == "de":
            prompt = f"Tool '{tool_name}' ausfuehren? [y/N]: "
        else:
            prompt = f"Run tool '{tool_name}'? [y/N]: "
        answer = input(prompt).strip().lower()
        return answer in {"y", "yes"}

    def _answer_without_tools(self, boosted_prompt: str) -> str:
        notice = (
            "User declined tool call. Answer with available context only."
            if self.language != "de"
            else "Nutzer hat Tool-Aufruf abgelehnt. Antworte nur mit vorhandenem Kontext."
        )
        prompt = f"{notice}\n\nInstruction:\n{boosted_prompt}\n\nAnswer clearly and concisely."
        return self._llm_generate(prompt)

    def _final_from_history(
        self,
        boosted_prompt: str,
        tool_history: list[dict],
        *,
        notice: str = "",
    ) -> str:
        if not tool_history:
            return self._answer_without_tools(boosted_prompt)
        router = self._get_tool_router()
        memory_context = notice.strip()
        followup = LLMToolRunner.build_tool_followup_history(
            boosted_prompt,
            memory_context,
            tool_history,
            router.schemas(),
            require_final=True,
        )
        response = self._llm_generate(followup)
        payload = LLMToolRunner.extract_json(response)
        if payload and "final" in payload:
            return str(payload["final"]).strip()
        return response.strip()

    def _record_history(self, role: str, content: str) -> None:
        if not content:
            return
        self.history.append({"role": role, "content": content})
        max_entries = max(4, self.history_limit * 2)
        if len(self.history) > max_entries:
            self.history = self.history[-max_entries:]

    def _maybe_store_summary(self) -> None:
        if not self.store_memory:
            return
        if not self.history:
            return
        if not hasattr(self.memory_manager, "write"):
            return
        summary = self._summarize_history()
        if not summary:
            return
        metadata = {
            "source": "llm_front",
            "session_id": self.session_id,
            "language": self.language,
        }
        try:
            self.memory_manager.write(
                key=f"llm_front_{self.session_id}",
                value=summary,
                metadata=metadata,
                importance=0.6,
            )
        except Exception:
            return

    def _summarize_history(self) -> Optional[str]:
        if not self.history:
            return None
        items = self.history[-self.history_limit :]
        lines = []
        for item in items:
            role = item.get("role", "user")
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            lines.append(f"{role}: {content}")
        if not lines:
            return None
        history_text = "\n".join(lines)
        if self.language == "de":
            prompt = (
                "Fasse die Konversation in 5-7 kurzen Bulletpoints zusammen. "
                "Fokussiere auf Ziele, Entscheidungen, offene Punkte.\n\n"
                f"Verlauf:\n{history_text}\n\nAntwort:"
            )
        else:
            prompt = (
                "Summarize the conversation in 5-7 short bullet points. "
                "Focus on goals, decisions, and open questions.\n\n"
                f"Transcript:\n{history_text}\n\nAnswer:"
            )
        return self._llm_generate(prompt)

    def _llm_generate(self, prompt: str) -> str:
        return self.llm.generate(
            prompt,
            thinking_mode=self.thinking_mode,
            max_thinking_tokens=self.max_thinking_tokens,
            temperature=0.2,
        )
