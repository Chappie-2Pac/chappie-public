from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.preflight_teaching_review_packet import inspect_packet


def _item(record_id: str, source: str, output: str, **extra: object) -> dict[str, object]:
    item: dict[str, object] = {
        "id": record_id,
        "source_id": f"source-{record_id}",
        "source_file": f"{record_id}.txt",
        "source_path": f"/tmp/{record_id}.txt",
        "source_sha256": "a" * 64,
        "source_excerpt": source,
        "unit_output": output,
        "quality_status": "accepted",
        "quality_flags": [],
        "review_decision": "pending",
        "control": False,
        "source_truncated": False,
        "unit_truncated": False,
    }
    item.update(extra)
    return item


def test_preflight_reports_grounding_and_duplicate_risks(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    packet.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "items": [
                    _item(
                        "good",
                        "Python uses indentation to define blocks.",
                        "- Python uses indentation to define blocks.",
                        control=True,
                    ),
                    _item(
                        "weak",
                        "Python uses indentation to define blocks.",
                        "- Quantum engines guarantee every result.",
                        quality_flags=["review_output_grounding"],
                        unit_truncated=True,
                    ),
                    _item(
                        "duplicate",
                        "Python uses indentation to define blocks.",
                        "- Python uses indentation to define blocks.",
                    ),
                ],
            }
        ),
        encoding="utf-8",
    )

    report = inspect_packet(packet)

    assert report["status"] == "ok"
    assert report["promotion"] == "blocked"
    assert report["human_review_required"] is True
    assert report["counts"] == {
        "items": 3,
        "controls": 1,
        "decision_pending": 3,
        "risk_items": 3,
        "clean_items": 0,
        "duplicate_output_groups": 1,
    }
    assert report["risk_counts"]["weak_output_support"] == 1
    assert report["risk_counts"]["existing_quality_flags"] == 1
    assert report["risk_counts"]["truncated_unit_output"] == 1
    assert report["risk_counts"]["duplicate_output"] == 2
    assert report["duplicate_output_groups"] == [["good", "duplicate"]]


def test_preflight_keeps_unknown_or_missing_provenance_visible(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    packet.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "items": [
                    {
                        "id": "missing",
                        "source_excerpt": "Source text",
                        "unit_output": "Output text",
                        "review_decision": "pending",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    report = inspect_packet(packet)

    item = report["items"][0]
    assert report["status"] == "ok"
    assert "provenance_shape" in item["risks"]
    assert set(item["provenance_issues"]) == {
        "missing_source_id",
        "missing_source_file",
        "missing_source_path",
        "missing_source_sha256",
    }


def test_preflight_can_measure_hash_bound_full_evidence(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    packet.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "items": [
                    _item(
                        "u1",
                        "Full source",
                        "- Full unit",
                        source_excerpt="Full source",
                        unit_output="- Full unit",
                        source_truncated=True,
                        unit_truncated=True,
                    )
                ],
            }
        ),
        encoding="utf-8",
    )
    records.write_text(
        json.dumps(
            {
                "unit_id": "u1",
                "source_sha256": "a" * 64,
                "input": "Full source text with additional context.",
                "output": "- Full unit output with additional detail.",
                "output_truncated": True,
            }
        ) + "\n",
        encoding="utf-8",
    )
    packet_payload = json.loads(packet.read_text(encoding="utf-8"))
    packet_payload["input_sha256"] = hashlib.sha256(records.read_bytes()).hexdigest()
    packet.write_text(json.dumps(packet_payload), encoding="utf-8")

    report = inspect_packet(packet, records_path=records)

    item = report["items"][0]
    assert report["status"] == "ok"
    assert report["evidence_mode"] == "full_jsonl_record"
    assert report["records_sha256"]
    assert item["source_chars"] > len("Full source")
    assert item["packet_source_truncated"] is True
    assert item["source_truncated"] is False
    assert "truncated_source_excerpt" not in item["risks"]
    assert "truncated_unit_evidence" in item["risks"]
