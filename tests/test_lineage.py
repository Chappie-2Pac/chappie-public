from chappie_core.lineage import compute_lineage_id


def test_compute_lineage_id_deterministic() -> None:
    basis = {
        "run_id": "run-1",
        "dataset_bytes": 1024,
        "dataset_records": 10,
        "manifest": "/path/manifest.json",
        "search_terms": ["alpha", "beta"],
    }
    reordered = {
        "dataset_records": 10,
        "dataset_bytes": 1024,
        "manifest": "/path/manifest.json",
        "search_terms": ["alpha", "beta"],
        "run_id": "run-1",
    }
    assert compute_lineage_id(basis) == compute_lineage_id(reordered)


def test_compute_lineage_id_changes_when_data_changes() -> None:
    base = {
        "run_id": "run-1",
        "dataset_bytes": 1024,
        "dataset_records": 10,
        "manifest": "/path/manifest.json",
    }
    altered = dict(base)
    altered["dataset_records"] = 11
    assert compute_lineage_id(base) != compute_lineage_id(altered)
