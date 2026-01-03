from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

from interfaces.llm_interface import LLMInterface
from interfaces.prompt_templates import tool_call_system
from interfaces.tool_router import ToolRouter
from memory.retrieval import build_memory_context


class LLMToolRunner:
    """
    Minimal JSON tool-calling loop over a generic LLM interface.
    """

    def __init__(
        self,
        llm: LLMInterface,
        tool_router: Optional[ToolRouter] = None,
    ) -> None:
        self.llm = llm
        self.tool_router = tool_router

    def run(
        self,
        instruction: str,
        *,
        memory_results: Optional[list[dict]] = None,
        use_tools: bool = False,
        thinking_mode: str = "adaptive",
        max_thinking_tokens: Optional[int] = None,
        temperature: float = 0.2,
        max_tool_calls: int = 2,
    ) -> str:
        memory_context = ""
        if memory_results:
            memory_context = build_memory_context(memory_results)

        if not use_tools or not self.tool_router:
            prompt = self._build_prompt(instruction, memory_context)
            return self.llm.generate(
                prompt,
                thinking_mode=thinking_mode,
                max_thinking_tokens=max_thinking_tokens,
                temperature=temperature,
            )

        tool_schemas = self.tool_router.schemas()
        tool_history: list[dict[str, Any]] = []
        attempts = max(1, int(max_tool_calls))

        for _ in range(attempts):
            if not tool_history:
                prompt = self._build_tool_prompt(instruction, memory_context, tool_schemas)
            else:
                prompt = self._build_tool_followup_history(
                    instruction,
                    memory_context,
                    tool_history,
                    tool_schemas,
                )
            response = self.llm.generate(
                prompt,
                thinking_mode=thinking_mode,
                max_thinking_tokens=max_thinking_tokens,
                temperature=temperature,
            )
            payload = self._extract_json(response)
            if payload is None:
                return response.strip()

            if "final" in payload:
                return str(payload["final"]).strip()

            if "tool" in payload:
                tool_name = str(payload.get("tool"))
                args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
                result = self.tool_router.call(tool_name, args)
                tool_history.append({"tool": tool_name, "args": args, "result": result})
                continue

            return response.strip()

        followup = self._build_tool_followup_history(
            instruction,
            memory_context,
            tool_history,
            tool_schemas,
            require_final=True,
        )
        response = self.llm.generate(
            followup,
            thinking_mode=thinking_mode,
            max_thinking_tokens=max_thinking_tokens,
            temperature=temperature,
        )
        payload = self._extract_json(response)
        if payload and "final" in payload:
            return str(payload["final"]).strip()
        return response.strip()

    @staticmethod
    def build_tool_prompt(
        instruction: str,
        memory_context: str,
        tool_schemas: list[dict],
    ) -> str:
        return LLMToolRunner._build_tool_prompt(instruction, memory_context, tool_schemas)

    @staticmethod
    def build_tool_followup(
        instruction: str,
        memory_context: str,
        tool_name: str,
        result: Any,
    ) -> str:
        return LLMToolRunner._build_tool_followup(instruction, memory_context, tool_name, result)

    @staticmethod
    def build_tool_followup_history(
        instruction: str,
        memory_context: str,
        tool_history: list[dict[str, Any]],
        tool_schemas: list[dict],
        *,
        require_final: bool = False,
    ) -> str:
        return LLMToolRunner._build_tool_followup_history(
            instruction,
            memory_context,
            tool_history,
            tool_schemas,
            require_final=require_final,
        )

    @staticmethod
    def extract_json(text: str) -> Optional[Dict[str, Any]]:
        return LLMToolRunner._extract_json(text)

    @staticmethod
    def _build_prompt(instruction: str, memory_context: str) -> str:
        if memory_context:
            return (
                "Context:\n"
                f"{memory_context}\n\n"
                "Instruction:\n"
                f"{instruction}\n\n"
                "Answer clearly and concisely."
            )
        return f"Instruction:\n{instruction}\n\nAnswer clearly and concisely."

    @staticmethod
    def _build_tool_prompt(
        instruction: str,
        memory_context: str,
        tool_schemas: list[dict],
    ) -> str:
        tools_json = json.dumps(tool_schemas, ensure_ascii=False, indent=2)
        system = tool_call_system(language="en", require_final=False)
        return (
            f"{system}\n"
            "Format:\n"
            "{\"tool\": \"tool_name\", \"args\": {\"key\": \"value\"}}\n"
            "or\n"
            "{\"final\": \"your response\"}\n\n"
            "Tools:\n"
            f"{tools_json}\n\n"
            "Memory Context:\n"
            f"{memory_context or '[none]'}\n\n"
            "Instruction:\n"
            f"{instruction}\n"
        )

    @staticmethod
    def _build_tool_followup_history(
        instruction: str,
        memory_context: str,
        tool_history: list[dict[str, Any]],
        tool_schemas: list[dict],
        *,
        require_final: bool = False,
    ) -> str:
        tools_json = json.dumps(tool_schemas, ensure_ascii=False, indent=2)
        history_json = json.dumps(tool_history, ensure_ascii=False, indent=2)
        final_line = tool_call_system(language="en", require_final=require_final)
        return (
            f"{final_line}\n"
            "Format:\n"
            "{\"tool\": \"tool_name\", \"args\": {\"key\": \"value\"}}\n"
            "or\n"
            "{\"final\": \"your response\"}\n\n"
            "Tools:\n"
            f"{tools_json}\n\n"
            "Tool history:\n"
            f"{history_json}\n\n"
            "Memory Context:\n"
            f"{memory_context or '[none]'}\n\n"
            "Instruction:\n"
            f"{instruction}\n"
        )

    @staticmethod
    def _build_tool_followup(
        instruction: str,
        memory_context: str,
        tool_name: str,
        result: Any,
    ) -> str:
        result_json = json.dumps(result, ensure_ascii=False, indent=2)
        return (
            "You are Chappie. A tool was called.\n"
            f"Tool: {tool_name}\n"
            f"Result:\n{result_json}\n\n"
            "Memory Context:\n"
            f"{memory_context or '[none]'}\n\n"
            "Instruction:\n"
            f"{instruction}\n\n"
            "Answer clearly and concisely."
        )

    @staticmethod
    def _extract_json(text: str) -> Optional[Dict[str, Any]]:
        raw = text.strip()
        if not raw:
            return None
        try:
            return json.loads(raw)
        except Exception:
            pass

        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
