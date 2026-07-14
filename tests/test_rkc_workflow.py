import json
from pathlib import Path

from chappie_core.config import ChappieConfig
from workflows.rkc_curation import RKCCurationWorkflow


def test_rkc_workflow_processes_queue_and_completes(tmp_path: Path):
    config = ChappieConfig()
    config = config.model_copy(
        update={
            "rkc": config.rkc.model_copy(
                update={
                    "enabled": True,
                    "save_artifacts": True,
                    "min_quality": 0.0,
                    "min_engineering_value": 0.0,
                }
            )
        }
    )

    workflow = RKCCurationWorkflow(
        name="rkc-test",
        config=config,
        artifact_dir=tmp_path,
    )
    workflow.add_unit("unit-1", "content", metadata={"source": "test"})
    workflow.add_unit("unit-2", "", metadata={"source": "test"})

    workflow.start()
    while workflow.state.value == "running":
        workflow.step()

    results = workflow.context["results"]
    assert len(results) == 2
    assert results[0]["decision"] == "include"
    assert results[0]["stored"] is True
    assert results[1]["decision"] == "exclude"
    assert results[1]["stored"] is False

    assert workflow.memory.stm.get("unit-1") is not None
    assert workflow.memory.stm.get("unit-2") is None
    assert workflow.state.value == "completed"

    summary = workflow.context["summary"]
    assert summary["total"] == 2
    assert summary["include"] == 1
    assert summary["exclude"] == 1

    artifact_path = Path(workflow.context["artifact_path"])
    assert artifact_path.exists()
    data = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert data["type"] == "rkc_curation_report"
    assert data["content"]["summary"]["total"] == 2
