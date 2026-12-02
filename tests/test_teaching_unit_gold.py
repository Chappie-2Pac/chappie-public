from __future__ import annotations

import json
from pathlib import Path

from scripts.evaluate_teaching_units import evaluate


def _unit(output: str, *, unit_id: str = "u1", chunk_index: int = 1) -> dict:
    return {
        "unit_id": unit_id,
        "source_id": "src-1",
        "source_file": "lesson.md",
        "source_path": "/tmp/lesson.md",
        "source_sha256": "a" * 64,
        "extraction_method": "markdown_local",
        "citation": "lesson.md :: Core [section_chars=0-100]",
        "chunk_index": chunk_index,
        "chunk_total": 1,
        "input": "The Rust engine preserves source provenance.",
        "output": output,
    }


def _gold(*, sample_size: int = 0) -> dict:
    return {
        "schema_version": 1,
        "manual_sample_size": sample_size,
        "thresholds": {
            "min_statement_recall": 1.0,
            "min_quote_recall": 1.0,
            "min_source_coverage": 1.0,
            "max_forbidden_matches": 0,
            "max_duplicate_ratio": 0.0,
            "require_provenance": True,
        },
        "documents": [
            {
                "source": "lesson.md",
                "required_statements": [
                    {"id": "provenance", "phrases": ["preserves source provenance"]}
                ],
                "required_quotes": ["Rust engine preserves source provenance."],
                "forbidden_phrases": ["invented fact"],
            }
        ],
    }


def test_gold_evaluator_passes_exact_assertion_and_quote():
    report = evaluate(
        [_unit("- Rust engine preserves source provenance.\n- Rust engine preserves source provenance.")],
        _gold(),
    )

    assert report["status"] == "pass"
    assert report["metrics"]["statement_recall"] == 1.0
    assert report["metrics"]["quote_recall"] == 1.0


def test_gold_evaluator_rejects_forbidden_or_missing_content():
    report = evaluate([_unit("- invented fact.")], _gold())

    assert report["status"] == "fail"
    assert report["automated_pass"] is False
    assert report["documents"][0]["forbidden_matches"]


def test_gold_evaluator_requires_human_sample_review():
    report = evaluate([_unit("- Rust engine preserves source provenance.")], _gold(sample_size=1))

    assert report["automated_pass"] is True
    assert report["status"] == "manual_review_pending"
    assert report["manual_sample_reviewed"] == 0


def test_gold_evaluator_rejects_human_sample_decision():
    unit = _unit("- Rust engine preserves source provenance.")
    report = evaluate(
        [unit],
        _gold(sample_size=1),
        manual_review={"u1": {"decision": "reject", "notes": "not specific enough"}},
    )

    assert report["status"] == "fail"
    assert report["manual_sample_rejected"] == 1
    assert report["manual_review_pass"] is False


def test_example_gold_fixture_is_valid_json():
    payload = json.loads(Path("quality_fixtures/teaching_gold.example.json").read_text())
    assert payload["schema_version"] == 1


def test_checked_in_example_gold_is_semantically_regression_checked():
    units_path = Path("quality_fixtures/example_run_intro.units.jsonl")
    gold = json.loads(Path("quality_fixtures/example_run_intro.gold.json").read_text())
    review = json.loads(
        Path("quality_fixtures/example_run_intro.manual_review.json").read_text()
    )
    units = [json.loads(line) for line in units_path.read_text().splitlines() if line.strip()]

    report = evaluate(units, gold, manual_review=review)

    assert report["status"] == "pass"
    assert report["manual_review_pass"] is True
