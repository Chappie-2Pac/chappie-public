import json
from pathlib import Path

from chappie_core.config import ChappieConfig, ChappieIdentity
from chappie_core.constraints import ConstraintKernel
from chappie_core.execution_pipeline import ExecutionPipeline
from memory.memory_manager import MemoryManager


def _load_artifact(path: str) -> dict:
    raw = Path(path).read_text(encoding="utf-8")
    return json.loads(raw)


def test_execution_pipeline_contract(tmp_path):
    config = ChappieConfig()
    constraints = ConstraintKernel()
    memory_manager = MemoryManager(persist=False)
    pipeline = ExecutionPipeline(
        config=config,
        constraints=constraints,
        memory_manager=memory_manager,
        artifact_dir=tmp_path,
    )

    result = pipeline.execute("Analyze the pipeline structure.")

    assert result["execution_id"]
    assert result["instruction"]
    assert result["verification"] is not None
    assert result["artifacts"]

    artifact_types = {artifact["type"] for artifact in result["artifacts"]}
    assert "execution_plan" in artifact_types
    assert "execution_summary" in artifact_types

    summary_ref = next(
        artifact for artifact in result["artifacts"] if artifact["type"] == "execution_summary"
    )
    summary_doc = _load_artifact(summary_ref["path"])
    assert summary_doc["type"] == "execution_summary"
    assert summary_doc["content"]["execution_id"] == result["execution_id"]
    assert summary_doc["content"]["status"] == result["status"]
    assert "verification" in summary_doc["content"]

    record = memory_manager.read_record(f"execution_{result['execution_id']}")
    assert record is not None


def test_execution_pipeline_rejects_missing_approval(tmp_path):
    config = ChappieConfig()
    constraints = ConstraintKernel()
    memory_manager = MemoryManager(persist=False)
    pipeline = ExecutionPipeline(
        config=config,
        constraints=constraints,
        memory_manager=memory_manager,
        artifact_dir=tmp_path,
    )

    result = pipeline.execute(
        "Run a protected action.",
        context={"requires_decision": True, "approved": False},
    )

    assert result["status"] == "rejected"
    assert result["plan"] is None
    assert result["verification"] is not None

    artifact_types = {artifact["type"] for artifact in result["artifacts"]}
    assert "execution_summary" in artifact_types
    assert "execution_plan" not in artifact_types


def test_execution_pipeline_rejects_empty_capabilities(tmp_path):
    identity = ChappieIdentity(allowed_capabilities=[])
    config = ChappieConfig(identity=identity)
    constraints = ConstraintKernel()
    memory_manager = MemoryManager(persist=False)
    pipeline = ExecutionPipeline(
        config=config,
        constraints=constraints,
        memory_manager=memory_manager,
        artifact_dir=tmp_path,
    )

    result = pipeline.execute("Analyze the system.")

    assert result["status"] == "rejected"
    assert result["plan"] is None
    assert result["verification"] is not None
