from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "custom-llm-lab" / "data_curator"))
import clean_and_chunk  # noqa: E402


def test_clean_and_chunk_does_not_sanitize_corruption_into_training_text():
    assert clean_and_chunk.clean_text("\ufeffUseful text.") == "Useful text."
    assert clean_and_chunk.clean_text("Useful\x00 text.") == ""
    assert clean_and_chunk.clean_code("Useful\ufffd code") == ""
