from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.build_review_handoff_manifest import build_manifest
from scripts.validate_review_handoff import validate_manifest


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture_files(tmp_path: Path) -> dict[str, Path]:
    records = tmp_path / "records.jsonl"
    records.write_text(
        "\n".join(
            json.dumps(
                {
                    "unit_id": f"u{index}",
                    "source_sha256": "a" * 64,
                    "input": f"source {index}",
                    "output": f"output {index}",
                }
            )
            for index in range(220)
        )
        + "\n",
        encoding="utf-8",
    )
    packet = tmp_path / "packet.json"
    packet.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-v1",
                "input_sha256": _sha(records),
                "items": [
                    {
                        "id": f"u{index}",
                        "control": index < 20,
                        "review_decision": "pending",
                        "review_dimensions": {
                            name: "pending"
                            for name in (
                                "source_faithfulness",
                                "specificity",
                                "completeness",
                                "no_invented_claims",
                                "duplicate_free",
                            )
                        },
                    }
                    for index in range(220)
                ],
            }
        ),
        encoding="utf-8",
    )
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(
            {
                "schema": "teaching-unit-review-preflight-v1",
                "packet_sha256": _sha(packet),
                "records_sha256": _sha(records),
                "status": "ok",
                "promotion": "blocked",
                "counts": {"items": 220, "controls": 20},
            }
        ),
        encoding="utf-8",
    )
    validation = tmp_path / "validation.json"
    validation.write_text(
        json.dumps(
            {
                "status": "ok",
                "promotion": "blocked",
                "counts": {"items": 220, "decision_pending": 220},
            }
        ),
        encoding="utf-8",
    )
    return {
        "packet": packet,
        "records": records,
        "preflight": preflight,
        "validation": validation,
        "control_gold": tmp_path / "control_gold.json",
    }


def _write_control_gold(files: dict[str, Path]) -> None:
    packet = json.loads(files["packet"].read_text(encoding="utf-8"))
    controls = {
        item["id"]: {
            "decision": "accept",
            "dimensions": {
                name: "pass"
                for name in (
                    "source_faithfulness",
                    "specificity",
                    "completeness",
                    "no_invented_claims",
                    "duplicate_free",
                )
            },
        }
        for item in packet["items"]
        if item["control"] is True
    }
    files["control_gold"].write_text(
        json.dumps(
            {
                "schema": "teaching-unit-control-gold-v1",
                "packet_sha256": _sha(files["packet"]),
                "records_sha256": _sha(files["records"]),
                "controls": controls,
            }
        )
        + "\n",
        encoding="utf-8",
    )


def test_handoff_binds_current_artifacts_and_stays_pending(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "ok"
    assert report["human_gate"] == "blocked"
    assert report["promotion"] == "blocked"
    assert set(report["pending"]) == {
        "reviewer_a", "reviewer_b", "agreement", "adjudication", "control_gold"
    }


def test_handoff_detects_changed_packet(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
    )
    files["packet"].write_text(files["packet"].read_text(encoding="utf-8") + "\n", encoding="utf-8")

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(error["kind"] == "artifact_hash_mismatch" for error in report["errors"])


def test_handoff_validates_separate_control_gold(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    _write_control_gold(files)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "ok"
    assert report["human_gate"] == "blocked"
    assert report["review_outputs"]["control_gold"] == "present"
    assert not any(error["kind"].startswith("control_gold_") for error in report["errors"])


def test_handoff_requires_deterministic_artifacts(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
    )
    files["packet"].unlink()

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert any(error["kind"] == "missing_artifact" for error in report["errors"])


def test_handoff_does_not_accept_agreement_without_human_gate(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    for name in ("review_a.json", "review_b.json"):
        (tmp_path / name).write_text("{}\n", encoding="utf-8")
    (tmp_path / "agreement.json").write_text(
        json.dumps({"status": "pass", "human_gate": "blocked"}) + "\n", encoding="utf-8"
    )
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
    )

    report = validate_manifest(manifest_path)

    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "agreement_does_not_pass_human_gate" for error in report["errors"])


def test_handoff_rejects_unbound_files_even_with_fake_passing_agreement(tmp_path: Path) -> None:
    files = _fixture_files(tmp_path)
    for name in ("review_a.json", "review_b.json"):
        (tmp_path / name).write_text(
            json.dumps({"status": "pass", "human_gate": "pass"}) + "\n",
            encoding="utf-8",
        )
    (tmp_path / "agreement.json").write_text(
        json.dumps({"status": "pass", "human_gate": "pass"}) + "\n", encoding="utf-8"
    )
    manifest_path = tmp_path / "handoff.json"
    build_manifest(
        packet_path=files["packet"],
        records_path=files["records"],
        preflight_path=files["preflight"],
        validation_path=files["validation"],
        output_path=manifest_path,
        review_a=tmp_path / "review_a.json",
        review_b=tmp_path / "review_b.json",
        adjudication=tmp_path / "adjudication.json",
        agreement=tmp_path / "agreement.json",
        control_gold=files["control_gold"],
    )

    report = validate_manifest(manifest_path)

    assert report["status"] == "invalid"
    assert report["human_gate"] == "blocked"
    assert any(error["kind"] == "invalid_review_schema" for error in report["errors"])
