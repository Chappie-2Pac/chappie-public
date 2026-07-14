import json
from pathlib import Path

from workflows.data_curation_pipeline import _append_dataset_version_index


def test_append_dataset_version_index_creates_lines(tmp_path: Path) -> None:
    target = tmp_path / "dataset_versions.jsonl"
    entry = {
        "run_id": "run-1",
        "created_at": "2026-01-01T00:00:00Z",
        "dataset_path": "storage/pipelines/run-1/train.jsonl",
        "dataset_sha256": "abc",
        "dataset_bytes": 1024,
        "dataset_records": 10,
        "lineage_id": "line-1",
    }
    _append_dataset_version_index(entry, index_path=target)
    _append_dataset_version_index(entry, index_path=target)

    contents = target.read_text(encoding="utf-8").strip().splitlines()
    assert len(contents) == 2
    assert json.loads(contents[0]) == entry
