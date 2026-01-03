import os

import pytest


if os.environ.get("CHAPPIE_RUN_CUSTOM_LLM_LAB_TESTS") != "1":
    pytest.skip(
        "custom-llm-lab tests require local model access; set CHAPPIE_RUN_CUSTOM_LLM_LAB_TESTS=1",
        allow_module_level=True,
    )

from c1_generator_critic_loop import generate


def test_generate_smoke() -> None:
    output = generate("Explain prompt engineering in one paragraph.")
    assert isinstance(output, str)
