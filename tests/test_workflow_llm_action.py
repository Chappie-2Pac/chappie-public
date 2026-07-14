from typing import Any, Dict, List, Optional

from chappie_core.config import CHAPPIE_CONFIG
from interfaces.llm_interface import LLMInterface
from scripts import run_chappie


class StubLLM(LLMInterface):
    def __init__(self, responses: List[str]) -> None:
        self._responses = list(responses)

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
        if not self._responses:
            return ""
        return self._responses.pop(0)

    def get_model_info(self) -> Dict[str, Any]:
        return {"model_name": "stub"}

    def supports_deep_thinking(self) -> bool:
        return False


def test_workflow_llm_generate_writes_artifact(tmp_path, monkeypatch):
    config = CHAPPIE_CONFIG.model_copy(
        update={"llm": CHAPPIE_CONFIG.llm.model_copy(update={"provider": "transformers"})}
    )

    monkeypatch.setattr(run_chappie, "build_llm", lambda _: StubLLM(["LLM output"]))

    workflow = {
        "id": "llm_test",
        "inputs": {"source": {"type": "repository", "path": "."}},
        "constraints": {
            "allow_suggestions": True,
            "allow_code_changes": False,
            "allow_goal_inference": False,
        },
        "steps": [
            {
                "id": "llm-step",
                "action": "llm.generate",
                "instruction": "Say hello.",
                "output": "llm_output",
            }
        ],
        "outputs": {
            "artifacts": [
                {
                    "type": "llm_output",
                    "name": "summary",
                    "format": "markdown",
                    "source_key": "llm_output",
                }
            ]
        },
    }

    output_root = tmp_path / "artifacts"
    written = run_chappie._run_workflow(
        workflow,
        source_root=tmp_path,
        output_root=output_root,
        config=config,
    )

    assert written
    output_path = output_root / "llm_output_summary.md"
    assert output_path.exists()
    assert "LLM output" in output_path.read_text(encoding="utf-8")
