from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).parents[1]))

import drop_redundant_teaching_units as redundant_v1
import drop_redundant_teaching_units_v2 as redundant_v2


def _database(path: Path) -> None:
    con = duckdb.connect(str(path))
    con.execute(
        "CREATE TABLE teaching_units (unit_id VARCHAR, unit_type VARCHAR, content JSON)"
    )
    con.execute(
        """
        CREATE TABLE teaching_unit_reviews (
            review_id VARCHAR, unit_id VARCHAR, decision VARCHAR,
            quality DOUBLE, clarity DOUBLE, engineering_value DOUBLE,
            redundancy DOUBLE, notes VARCHAR, created_at TIMESTAMP
        )
        """
    )
    text = "A deterministic source fact about pipeline provenance. " * 12
    for unit_id in ("dropped", "candidate"):
        con.execute(
            "INSERT INTO teaching_units VALUES (?, 'curated', ?)",
            [unit_id, json.dumps({"topic": "Pipeline", "core_idea": text, "text": text})],
        )
    con.executemany(
        "INSERT INTO teaching_unit_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ["old-keep", "dropped", "keep", 0.9, 0.9, 0.9, 0.0, "old", "2025-01-01"],
            ["new-drop", "dropped", "drop", 0.2, 0.2, 0.2, 0.9, "new", "2025-01-02"],
            ["candidate-keep", "candidate", "keep", 0.9, 0.9, 0.9, 0.0, "keep", "2025-01-01"],
        ],
    )
    con.close()


def test_redundancy_v1_respects_latest_drop_decision(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "data_curator.db"
    _database(db_path)
    monkeypatch.setattr(redundant_v1, "DB_PATH", str(db_path))

    redundant_v1.main()

    con = duckdb.connect(str(db_path), read_only=True)
    count = con.execute("SELECT COUNT(*) FROM teaching_unit_reviews").fetchone()[0]
    con.close()
    assert count == 3


def test_redundancy_v2_respects_latest_drop_decision(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "data_curator.db"
    _database(db_path)
    monkeypatch.setattr(redundant_v2, "DB_PATH", str(db_path))

    redundant_v2.main()

    con = duckdb.connect(str(db_path), read_only=True)
    count = con.execute("SELECT COUNT(*) FROM teaching_unit_reviews").fetchone()[0]
    con.close()
    assert count == 3
