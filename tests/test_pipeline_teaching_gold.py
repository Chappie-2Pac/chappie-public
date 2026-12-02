from __future__ import annotations

import json
from pathlib import Path

from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def test_pipeline_evaluate_runs_teaching_gold_and_records_metrics(tmp_path: Path):
    workspace_root = tmp_path / "runs"
    gold_path = tmp_path / "gold.json"
    gold_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "manual_sample_size": 0,
                "thresholds": {
                    "min_statement_recall": 1.0,
                    "min_quote_recall": 1.0,
                    "min_source_coverage": 1.0,
                    "max_duplicate_ratio": 0.0,
                    "require_provenance": True,
                },
                "documents": [
                    {
                        "source": "lesson.md",
                        "required_statements": [{"phrases": ["Rust preserves provenance"]}],
                        "required_quotes": ["Rust preserves provenance."],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    spec = PipelineSpec(
        task="gold-test",
        workspace_root=workspace_root,
        curator_root=tmp_path,
        run_id="gold-run",
        teaching_gold_path=gold_path,
    )
    pipeline = DataCurationPipeline(spec)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)
    dataset = pipeline.workspace / "training_ready_units.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "unit_id": "u1",
                "source_id": "src1",
                "source_file": "lesson.md",
                "source_path": str(tmp_path / "lesson.md"),
                "source_sha256": "a" * 64,
                "extraction_method": "test",
                "citation": "lesson.md :: Core [section_chars=0-30]",
                "chunk_index": 1,
                "chunk_total": 1,
                "input": "Rust preserves provenance.",
                "output": "- Rust preserves provenance.",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    pipeline.step_evaluate()

    assert pipeline.stats["teaching_gold"]["status"] == "pass"
    assert Path(pipeline.outputs["teaching_gold_report"]).exists()
