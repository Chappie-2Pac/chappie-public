import json
from pathlib import Path

from workflows.data_curation_pipeline import _append_run_model_index


def test_append_run_model_index_writes_entries(tmp_path: Path) -> None:
    target = tmp_path / "run_model_index.jsonl"
    entry = {
        "run_id": "run-42",
        "dataset_version": "storage/pipelines/run-42/dataset_version.json",
        "lineage_id": "line-42",
        "model_id": "model-7b",
        "training_report": "storage/pipelines/run-42/training_report.json",
        "training_export": "storage/pipelines/run-42/training_export.json",
        "engine": "unsloth",
        "status": "done",
    }
    _append_run_model_index(entry, index_path=target)

    contents = target.read_text(encoding="utf-8").strip()
    assert contents
    payload = json.loads(contents)
    assert payload == entry
