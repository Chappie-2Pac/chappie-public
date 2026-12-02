from __future__ import annotations

from pathlib import Path

import pytest

from scripts.refine_teaching_units import _refine_unit, parse_args


class _FailingLLM:
    def generate(self, *args, **kwargs):
        raise RuntimeError("synthetic failure")


def _refine(unit: dict):
    return _refine_unit(
        _FailingLLM(),
        unit,
        language="en",
        thinking_mode="fast",
        max_tokens=8,
        temperature=0.0,
        max_output_chars=1000,
        boost_mode="off",
        boost_use_llm=False,
        boost_settings={},
        boost_language="en",
        source_root=Path("."),
        require_quote=True,
        quote_min_words=3,
        max_retries=0,
    )


def test_refiner_marks_extractive_fallback_and_rechecks_quote():
    refined, fallback = _refine(
        {
            "instruction": "Summarize",
            "source_excerpt": "A local pipeline produces reproducible teaching units.",
            "output": "old output",
        }
    )

    assert fallback is True
    assert refined["refined_by"] == "extractive_fallback"
    assert refined["refinement_fallback_kind"] == "extractive_fallback"
    assert refined["refinement_quote_ok"] is True


def test_refiner_does_not_claim_quote_for_unrelated_original_output():
    refined, fallback = _refine(
        {
            "instruction": "Summarize",
            "source_excerpt": "",
            "output": "unrelated original output",
        }
    )

    assert fallback is True
    assert refined["refined_by"] == "original_output"
    assert refined["refinement_quote_ok"] is False


def test_supported_refiner_providers_exclude_ollama(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        [
            "refine_teaching_units.py",
            "--input",
            "input.jsonl",
            "--output",
            "output.jsonl",
            "--provider",
            "ollama",
        ],
    )
    with pytest.raises(SystemExit):
        parse_args()
