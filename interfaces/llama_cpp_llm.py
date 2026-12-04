from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Optional, Dict, Any, List

from chappie_core.settings_store import MAX_REASONING_TOKENS
from chappie_core.tool_resolution import resolve_tool
from interfaces.llm_interface import LLMInterface


class LlamaCppLLM(LLMInterface):
    """
    Minimal llama.cpp CLI adapter (expects a local GGUF model).
    """

    def __init__(
        self,
        model_path: str,
        *,
        binary_path: str = "llama-cli",
        context_length: int = 4096,
        gpu_layers: int = 20,
        threads: int = 4,
        max_new_tokens: int = 512,
        temperature: float = 0.2,
    ) -> None:
        self.model_path = Path(model_path)
        self.binary_path = binary_path
        self.context_length = context_length
        self.gpu_layers = gpu_layers
        self.threads = threads
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature

    def _resolve_binary(self) -> str:
        if Path(self.binary_path).exists():
            return str(self.binary_path)

        for candidate in (self.binary_path, "llama-cli", "main", "llama"):
            resolved = resolve_tool(candidate)
            if resolved:
                return resolved

        raise RuntimeError("llama.cpp binary not found (expected llama-cli or main).")

    def generate(
        self,
        prompt: str,
        *,
        context: Optional[str] = None,
        thinking_mode: str = "adaptive",
        max_thinking_tokens: Optional[int] = None,
        temperature: float = 0.2,
        stop: Optional[list[str]] = None,
    ) -> str:
        if not self.model_path.exists():
            raise FileNotFoundError(f"Model path not found: {self.model_path}")

        binary = self._resolve_binary()
        full_prompt = prompt if not context else f"{context}\n\n{prompt}"
        max_tokens = self._resolve_max_tokens(thinking_mode, max_thinking_tokens)
        temp = temperature if temperature is not None else self.temperature

        cmd = [
            binary,
            "-m",
            str(self.model_path),
            "-p",
            full_prompt,
            "-n",
            str(max_tokens),
            "-c",
            str(self.context_length),
            "-t",
            str(self.threads),
            "--temp",
            str(temp),
            "--single-turn",
            "--no-display-prompt",
            "--no-show-timings",
        ]

        if self.gpu_layers is not None and self.gpu_layers >= 0:
            cmd.extend(["-ngl", str(self.gpu_layers)])

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "llama.cpp invocation failed.")

        output = result.stdout or ""
        text = self._strip_prompt(output, full_prompt)
        text = self._strip_cli_noise(text)
        text = self._apply_stop_sequences(text, stop)
        return text.strip()

    def _resolve_max_tokens(
        self,
        thinking_mode: str,
        max_thinking_tokens: Optional[int],
    ) -> int:
        if max_thinking_tokens is not None:
            return min(MAX_REASONING_TOKENS, max(1, max_thinking_tokens))
        if thinking_mode == "fast":
            return max(1, min(256, self.max_new_tokens))
        if thinking_mode == "deep":
            return max(1, self.max_new_tokens * 2)
        return max(1, self.max_new_tokens)

    def _strip_prompt(self, output: str, prompt: str) -> str:
        idx = output.find(prompt)
        if idx == -1:
            return output
        return output[idx + len(prompt):]

    @staticmethod
    def _strip_cli_noise(output: str) -> str:
        """Remove llama-cli's interactive footer from subprocess output."""
        for marker in ("\n[ Prompt:", "\nExiting..."):
            idx = output.find(marker)
            if idx != -1:
                output = output[:idx]
        return output

    def _apply_stop_sequences(self, text: str, stop: Optional[List[str]]) -> str:
        if not stop:
            return text

        earliest = None
        for token in stop:
            idx = text.find(token)
            if idx == -1:
                continue
            if earliest is None or idx < earliest:
                earliest = idx

        if earliest is None:
            return text
        return text[:earliest]

    def get_model_info(self) -> Dict[str, Any]:
        return {
            "provider": "llama_cpp",
            "model_path": str(self.model_path),
            "context_length": self.context_length,
            "gpu_layers": self.gpu_layers,
            "threads": self.threads,
            "max_new_tokens": self.max_new_tokens,
        }

    def supports_deep_thinking(self) -> bool:
        return True
