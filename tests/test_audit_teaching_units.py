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
