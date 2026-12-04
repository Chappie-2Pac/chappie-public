from __future__ import annotations

import json
from pathlib import Path

from scripts.evaluate_teaching_units import _sample_units, evaluate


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


def test_gold_evaluator_can_require_semantic_review_dimensions():
    unit = _unit("- Rust engine preserves source provenance.")
    gold = _gold(sample_size=1)
    gold["manual_review_dimensions"] = [
        "source_faithfulness",
        "specificity",
        "completeness",
        "no_invented_claims",
        "duplicate_free",
    ]
    review = {
        "u1": {
            "decision": "accept",
            "notes": "The statement is directly supported by the excerpt.",
            "dimensions": {
                "source_faithfulness": "pass",
                "specificity": "pass",
                "completeness": "pass",
                "no_invented_claims": "pass",
                "duplicate_free": "pass",
            },
        }
    }

    report = evaluate([unit], gold, manual_review=review)

    assert report["status"] == "pass"
    assert report["manual_review_pass"] is True
    assert report["manual_review_dimensions_required"] == gold["manual_review_dimensions"]


def test_gold_evaluator_keeps_missing_review_dimensions_pending():
    unit = _unit("- Rust engine preserves source provenance.")
    gold = _gold(sample_size=1)
    gold["manual_review_dimensions"] = ["source_faithfulness"]

    report = evaluate(
        [unit],
        gold,
        manual_review={"u1": {"decision": "accept", "dimensions": {}}},
    )

    assert report["status"] == "manual_review_pending"
    assert report["manual_sample_reviewed"] == 0
    assert report["manual_sample"][0]["review_status"] == "pending_dimensions"


def test_gold_evaluator_treats_failed_dimensions_as_rejection():
    unit = _unit("- Rust engine preserves source provenance.")
    gold = _gold(sample_size=1)
    gold["manual_review_dimensions"] = ["source_faithfulness", "completeness"]

    report = evaluate(
        [unit],
        gold,
        manual_review={
            "u1": {
                "decision": "accept",
                "dimensions": {
                    "source_faithfulness": "pass",
                    "completeness": "fail",
                },
            }
        },
    )

    assert report["status"] == "fail"
    assert report["manual_sample_reviewed"] == 1
    assert report["manual_sample_rejected"] == 1
    assert report["manual_review_dimension_failures"] == 1
    assert report["manual_sample"][0]["review_status"] == "reject"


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


def test_checked_in_multi_source_gold_uses_review_rubric():
    root = Path("quality_fixtures")
    units = [
        json.loads(line)
        for line in (root / "multi_source_teaching.units.jsonl").read_text().splitlines()
        if line.strip()
    ]
    gold = json.loads((root / "multi_source_teaching.gold.json").read_text())
    review = json.loads((root / "multi_source_teaching.manual_review.json").read_text())

    report = evaluate(units, gold, manual_review=review)

    assert report["status"] == "pass"
    assert report["metrics"]["min_source_coverage"] == 1.0
    assert report["manual_review_dimensions_required"] == gold["manual_review_dimensions"]
    assert report["manual_review_pass"] is True


def test_manual_sample_prefers_distinct_sources_for_small_samples():
    units = [
        _unit("- a", unit_id="a-1"),
        {**_unit("- b", unit_id="b-1"), "source_file": "other.md"},
        {**_unit("- c", unit_id="c-1"), "source_file": "third.md"},
    ]

    sample = _sample_units(units, 2)

    assert len(sample) == 2
    assert len({item["source"] for item in sample}) == 2


def test_gold_evaluator_fails_closed_for_ambiguous_source_names():
    unit = _unit("- Rust engine preserves source provenance.")
    gold = _gold(sample_size=0)
    gold["documents"].append(dict(gold["documents"][0]))

    report = evaluate([unit], gold)

    assert report["status"] == "fail"
    assert report["ambiguous_source_matches"]
    assert report["unlisted_units"] == 1
