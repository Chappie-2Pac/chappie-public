from __future__ import annotations

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")


CURATOR_ROOT = Path(__file__).parents[1] / "custom-llm-lab" / "data_curator"
sys.path.insert(0, str(CURATOR_ROOT))

import c1_generator_critic_loop as c1  # noqa: E402


class _Tokenizer:
    pad_token_id = 0
    eos_token_id = 2

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
        assert tokenize is False
        assert add_generation_prompt is True
        return messages[0]["content"] + "\nassistant:"

    def __call__(self, _prompt, *, return_tensors):
        assert return_tensors == "pt"
        return {"input_ids": torch.tensor([[1, 2]])}

    def decode(self, _tokens, *, skip_special_tokens):
        assert skip_special_tokens is True
        return "generated response"


class _Model:
    device = torch.device("cpu")

    def parameters(self):
        yield torch.zeros(1)

    def generate(self, **kwargs):
        assert kwargs["max_new_tokens"] == 7
        return torch.tensor([[1, 2, 3]])


def test_c1_imports_without_loading_and_generates_lazily(monkeypatch):
    monkeypatch.setattr(c1, "_load_model", lambda **_kwargs: (_Tokenizer(), _Model()))

    assert c1.generate("Explain a mechanism.", max_new_tokens=7) == "generated response"


def test_c1_rejects_empty_prompt():
    with pytest.raises(ValueError, match="non-empty"):
        c1.generate("   ")
