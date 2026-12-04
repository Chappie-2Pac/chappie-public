import json
from pathlib import Path

from chappie_core.dataset_explorer import render_text, summarize_workspace


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _write_jsonl(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_summarize_workspace_reports_expected_fields(tmp_path: Path) -> None:
    workspace = tmp_path / "run123"
    workspace.mkdir()

    outputs_root = workspace
    pipeline_summary = {
        "run_id": "run123",
        "task": "Test Run",
        "state": "completed",
        "steps_run": ["scan", "transcribe", "teach"],
        "steps_skipped": [],
        "outputs": {
            "extract_errors": str((outputs_root / "extract_errors.jsonl").as_posix()),
            "subtitle_missing": str((outputs_root / "subtitle_missing.jsonl").as_posix()),
            "subtitle_audit": str((outputs_root / "subtitle_audit.jsonl").as_posix()),
            "training_report": str((outputs_root / "training_report.json").as_posix()),
        },
    }
    _write_json(workspace / "pipeline_summary.json", pipeline_summary)

    dataset_version = {
        "dataset_records": 42,
        "dataset_bytes": 12345,
        "dataset_sha256": "abc",
        "created_at": "2026-01-01T00:00:00Z",
        "lineage_id": "lin123",
        "lineage": {"sources": ["source1.pdf", "/data/video.mp4"]},
        "diff": {"added": 5, "removed": 2, "unchanged": 35, "limited": False, "previous_run_id": "run122"},
    }
    _write_json(workspace / "dataset_version.json", dataset_version)

    _write_json(workspace / "quality_report.json", {"total": 12, "kept": 11})
    _write_json(workspace / "eval_report.json", {"records": 12, "avg_chars": 2000})
    _write_json(
        workspace / "pipeline_quality_report.json",
        {
            "coverage": {
                "extract": {"total_sources": 1, "covered_sources": 1, "coverage_percent": 100},
                "teach": {"total_sources": 1, "covered_sources": 1, "coverage_percent": 100},
            },
            "scan": {
                "raw_sources": 2,
                "filtered_sources": 1,
                "dropped_sources": [],
                "filter_report": {"total": 1, "kept": 1, "dropped_allow": 0, "dropped_deny": 0},
            },
        },
    )

    _write_json(workspace / "training_report.json", {"engine": "dummy", "status": "ok", "determinism": "soft", "seed": 42})
    _write_jsonl(workspace / "extract_errors.jsonl", ["error1"])
    _write_jsonl(workspace / "subtitle_missing.jsonl", ["path1"])
    _write_jsonl(workspace / "subtitle_audit.jsonl", ["audit1"])

    summary = summarize_workspace(workspace)
    assert summary["run_id"] == "run123"
    assert summary["dataset_version"]["records"] == 42
    assert summary["dataset_version"]["lineage_id"] == "lin123"
    assert summary["dataset_diff"]["added"] == 5
    assert summary["coverage"]["extract"]["coverage_percent"] == 100
    assert summary["errors"]["extract_errors"] == 1
    assert summary["training_report"]["determinism"] == "soft"
    text_output = render_text(summary)
    assert "Dataset:" in text_output
    assert "- extract: 100% (1/1)" in text_output
    assert "- lineage_id: lin123" in text_output
    assert "- added: 5" in text_output
    assert "- engine: dummy" in text_output
