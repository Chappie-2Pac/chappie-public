from typing import Any, Dict, List, Optional

from interfaces.llm_interface import LLMInterface
from interfaces.llm_tool_runner import LLMToolRunner
from interfaces.llm_tools import build_default_tool_router
from memory.memory_manager import MemoryManager


class StubLLM(LLMInterface):
    def __init__(self, responses: List[str]) -> None:
        self._responses = list(responses)
        self.calls: List[str] = []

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
        self.calls.append(prompt)
        if not self._responses:
            return ""
        return self._responses.pop(0)

    def get_model_info(self) -> Dict[str, Any]:
        return {"model_name": "stub"}

    def supports_deep_thinking(self) -> bool:
        return False


def test_llm_tool_runner_tool_call(tmp_path):
    memory = MemoryManager(persist=False)
    memory.write("note1", "alpha beta")

    router = build_default_tool_router(
        source_root=tmp_path,
        memory_manager=memory,
        include_tools=["memory.search"],
    )
    llm = StubLLM(
        [
            '{"tool": "memory.search", "args": {"query": "alpha"}}',
            "done",
        ]
    )
    runner = LLMToolRunner(llm, router)
    result = runner.run("Find alpha", use_tools=True)

    assert result == "done"
    assert len(llm.calls) == 2
