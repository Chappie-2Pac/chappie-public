from __future__ import annotations

from pathlib import Path

from chappie_core.config import CHAPPIE_CONFIG
from chappie_core.llm_interface import LLMInterfacePipeline
from chappie_core.log_router import LogRouter
from memory.memory_manager import MemoryManager


def test_llm_interface_pipeline_basic(tmp_path: Path):
    human_log = tmp_path / "human.log"
    security_log = tmp_path / "security.jsonl"
    log_router = LogRouter(human_log_path=human_log, security_log_path=security_log)
    memory = MemoryManager(persist=False)
    pipeline = LLMInterfacePipeline(
        config=CHAPPIE_CONFIG,
        settings={},
        memory_manager=memory,
        log_router=log_router,
    )

    result = pipeline.run("Hallo Chappie")

    assert result["status"] == "ok"
    assert result["intent"] == "general"
    assert "Chappie LLM-Interface" in result["response"]
    assert human_log.exists()
    log_text = human_log.read_text(encoding="utf-8")
    assert "[llm_start]" in log_text
