from __future__ import annotations

import json

import pytest

from chappie_core.training_adapter import collect_training_status, resolve_engine


def test_stub_training_output_is_not_reported_ready(tmp_path):
    output_dir = tmp_path / "model"
    output_dir.mkdir()
    (output_dir / "train_transformers_stub.json").write_text(
        json.dumps({"status": "stub", "reason": "missing_dependencies"}),
        encoding="utf-8",
    )

    status = collect_training_status(output_dir, engine_name="transformers")

    assert status.status == "stub"
    assert status.note and "no model weights" in status.note


def test_unknown_training_engine_is_rejected():
    with pytest.raises(ValueError, match="Unknown training engine"):
        resolve_engine("does-not-exist")
