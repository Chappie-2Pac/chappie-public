from __future__ import annotations

import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")


CURATOR_ROOT = Path(__file__).parents[1] / "custom-llm-lab" / "data_curator"
sys.path.insert(0, str(CURATOR_ROOT))

import teaching_unit_critic_llm_c11 as c11  # noqa: E402
import teaching_unit_generator_c2 as c2  # noqa: E402


class _Tokenizer:
    pad_token_id = 0
    eos_token_id = 2

    def __call__(self, _prompt, *, return_tensors):
        assert return_tensors == "pt"
        return {"input_ids": torch.tensor([[1, 2]])}

    def decode(self, _tokens, *, skip_special_tokens):
        assert skip_special_tokens is True
        return '{"decision":"keep","critique_reason":"grounded"}'


class _Model:
    device = torch.device("cpu")

    def generate(self, **kwargs):
        assert kwargs["do_sample"] is False
        return torch.tensor([[1, 2, 3]])


def test_legacy_llm_modules_import_without_loading(monkeypatch):
    monkeypatch.setattr(c2, "_load_model", lambda **_kwargs: (_Tokenizer(), _Model()))
    monkeypatch.setattr(c11, "_load_model", lambda **_kwargs: (_Tokenizer(), _Model()))

    repaired = c2.repair_unit("A source mechanism.", {"decision": "revise"}, max_new_tokens=3)
    review = c11.run_critic("A source mechanism.", max_new_tokens=3)

    assert repaired
    assert review["decision"] == "keep"
