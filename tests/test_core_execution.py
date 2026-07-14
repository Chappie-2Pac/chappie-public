from pathlib import Path

from chappie_core.config import ChappieConfig
from chappie_core.constraints import ConstraintKernel
from chappie_core.core import ChappieCore
from memory.memory_manager import MemoryManager


def test_core_execute_creates_artifacts_and_memory(tmp_path):
    config = ChappieConfig()
    constraints = ConstraintKernel()
    memory_manager = MemoryManager(persist=False)
    core = ChappieCore(
        config=config,
        constraints=constraints,
        memory_manager=memory_manager,
        artifact_dir=tmp_path,
    )
    core.initialize()

    result = core.execute("Analyze the module layout.")

    assert result["status"] == "accepted"
    assert result["plan"] is not None
    assert result["steps"]

    artifacts = result["artifacts"]
    assert artifacts
    artifact_types = {artifact["type"] for artifact in artifacts}
    assert "execution_plan" in artifact_types
    assert "execution_summary" in artifact_types

    for artifact in artifacts:
        assert Path(artifact["path"]).exists()

    record = memory_manager.read_record(f"execution_{result['execution_id']}")
    assert record is not None
    payload = record.content
    assert payload["execution_id"] == result["execution_id"]
    assert payload["artifact_ids"]


def test_core_execute_rejects_invalid_capability(tmp_path):
    config = ChappieConfig()
    config = config.model_copy(
        update={
            "identity": config.identity.model_copy(
                update={"allowed_capabilities": ["self_modify"]}
            )
        }
    )
    constraints = ConstraintKernel()
    memory_manager = MemoryManager(persist=False)
    core = ChappieCore(
        config=config,
        constraints=constraints,
        memory_manager=memory_manager,
        artifact_dir=tmp_path,
    )
    core.initialize()

    result = core.execute("Run a forbidden action.")

    assert result["status"] == "rejected"
    artifact_types = {artifact["type"] for artifact in result["artifacts"]}
    assert "execution_summary" in artifact_types
    assert "execution_plan" not in artifact_types

    record = memory_manager.read_record(f"execution_{result['execution_id']}")
    assert record is not None
