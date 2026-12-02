from __future__ import annotations

import json
from pathlib import Path

from scripts.audit_teaching_units import audit


def test_teaching_unit_audit_reports_coverage_and_skip_reasons(tmp_path: Path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    (source_root / "lesson.md").write_text("# Lesson\n\nPython uses indentation.", encoding="utf-8")
    (source_root / "empty.txt").write_text("\n", encoding="utf-8")
    (source_root / "ignored.bin").write_bytes(b"binary")
    units = tmp_path / "units.jsonl"
    units.write_text(
        json.dumps(
            {
                "unit_id": "u1",
                "source_id": "src1",
                "source_file": "lesson.md",
                "source_path": str(source_root / "lesson.md"),
                "source_sha256": "a" * 64,
                "extraction_method": "markdown_local",
                "citation": "lesson.md :: Lesson",
                "chunk_index": 1,
                "chunk_total": 1,
                "input": "Python uses indentation.",
                "output": "- Python uses indentation.",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = audit(units, source_root, sample_size=1)

    assert report["source_inventory"]["total_sources"] == 3
    assert report["source_inventory"]["represented_sources"] == 1
    assert report["source_inventory"]["status_reasons"]["empty_source"] == 1
    assert report["source_inventory"]["status_reasons"]["unsupported_extension"] == 1
    assert report["units"]["provenance_complete_ratio"] == 1.0
    assert report["status"] == "review"


def test_teaching_unit_audit_records_explicit_rubric_review(tmp_path: Path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    source = source_root / "lesson.txt"
    source.write_text("Python uses indentation to define blocks and scopes.", encoding="utf-8")
    units = tmp_path / "units.jsonl"
    units.write_text(
        json.dumps(
            {
                "unit_id": "u1",
                "source_id": "src1",
                "source_file": source.name,
                "source_path": str(source),
                "source_sha256": "a" * 64,
                "extraction_method": "local_text",
                "citation": "lesson.txt",
                "input": source.read_text(encoding="utf-8"),
                "output": "- Python uses indentation to define blocks and scopes.",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    dimensions = {name: "pass" for name in (
        "source_faithfulness",
        "specificity",
        "completeness",
        "no_invented_claims",
        "duplicate_free",
    )}

    report = audit(
        units,
        source_root,
        sample_size=1,
        manual_review={"u1": {"decision": "accept", "dimensions": dimensions}},
    )

    assert report["manual_sample_reviewed"] == 1
    assert report["manual_sample_rejected"] == 0
    assert report["manual_sample_pending"] == 0
    assert report["manual_review_pass"] is True
    assert report["manual_review_sample"][0]["review_status"] == "accept"


def test_teaching_unit_audit_accounts_for_short_course_stubs(tmp_path: Path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    (source_root / "coming-soon.txt").write_text("# Coming Soon", encoding="utf-8")
    (source_root / "resource-pointer.txt").write_text(
        "Download the code files from resources", encoding="utf-8"
    )
    (source_root / "question-stub.txt").write_text(
        "What is the primary benefit of this lecture?", encoding="utf-8"
    )
    (source_root / "short-unknown.txt").write_text(
        "A video model learns features from data.", encoding="utf-8"
    )
    units = tmp_path / "units.jsonl"
    units.write_text("", encoding="utf-8")

    report = audit(units, source_root, sample_size=0)

    inventory = report["source_inventory"]
    assert inventory["status_reasons"] == {
        "below_min_chars": 1,
        "intentional_non_teaching_stub": 3,
    }
    assert inventory["intentional_non_teaching_sources"] == 3
    assert inventory["content_sources"] == 1
    assert inventory["content_coverage"] == 0.0
    classifications = {
        item["content_classification"]
        for item in inventory["sources"]
    }
    assert classifications == {
        "course_placeholder",
        "resource_pointer",
        "question_stub",
        None,
    }


def test_teaching_unit_audit_does_not_guess_duplicate_basenames(tmp_path: Path):
    source_root = tmp_path / "sources"
    first = source_root / "one" / "lesson.txt"
    second = source_root / "two" / "lesson.txt"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    first.write_text("First lesson source.", encoding="utf-8")
    second.write_text("Second lesson source.", encoding="utf-8")
    units = tmp_path / "units.jsonl"
    units.write_text(
        json.dumps(
            {
                "unit_id": "ambiguous",
                "source_file": "lesson.txt",
                "input": "First lesson source.",
                "output": "- First lesson source.",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = audit(units, source_root, sample_size=0)

    assert report["source_inventory"]["represented_sources"] == 0
    assert report["source_inventory"]["unit_reference_issues"] == {
        "ambiguous_source_basename": 1
    }
    assert report["status"] == "review"


def test_broad_fidelity_evidence_artifact_is_explicitly_partial() -> None:
    artifact = json.loads(
        (Path(__file__).resolve().parents[1] / "quality_fixtures" / "broad_v6_manual_review.example.json")
        .read_text(encoding="utf-8")
    )
    assert artifact["snapshot"]["manual_sample_size"] == 12
    assert artifact["snapshot"]["accepted"] == 4
    assert artifact["snapshot"]["rejected"] == 8
    assert artifact["snapshot"]["pending"] == 0
    assert "not an independent two-reviewer gold standard" in artifact["reviewer_model"]

    coverage = json.loads(
        (Path(__file__).resolve().parents[1] / "quality_fixtures" / "broad_v6_source_coverage.example.json")
        .read_text(encoding="utf-8")
    )
    assert coverage["snapshot"]["source_inventory"] == 2627
    assert coverage["snapshot"]["represented_teaching_sources"] == 2598
    assert coverage["snapshot"]["intentional_non_teaching_sources"] == 29
    assert coverage["snapshot"]["content_coverage"] == 1.0
    assert len(coverage["excluded_non_teaching_sources"]) == 29
    assert coverage["snapshot"]["unclassified_unrepresented_sources"] == 0
