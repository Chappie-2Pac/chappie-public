from memory.memory_manager import MemoryManager
from memory.schemas import MemoryRecord
from reasoning.rkc import ReflexiveKnowledgeCurriculum


def test_rkc_include_decision_when_thresholds_met():
    rkc = ReflexiveKnowledgeCurriculum(
        enabled=True,
        min_quality=0.3,
        min_engineering_value=0.3,
        min_curriculum_level=1,
        max_curriculum_level=5,
    )

    decision = rkc.evaluate_unit("unit-1", "x" * 500)

    assert decision.decision == "include"
    assert decision.curriculum_level is not None
    assert 1 <= decision.curriculum_level <= 5


def test_rkc_exclude_empty_content():
    rkc = ReflexiveKnowledgeCurriculum(enabled=True)

    decision = rkc.evaluate_unit("unit-empty", "")

    assert decision.decision == "exclude"
    assert decision.quality == 0.0
    assert decision.engineering_value == 0.0


def test_memory_manager_attaches_rkc_metadata_and_stores():
    rkc = ReflexiveKnowledgeCurriculum(
        enabled=True,
        min_quality=0.0,
        min_engineering_value=0.0,
    )
    mm = MemoryManager(rkc=rkc)

    record = MemoryRecord(id="unit-2", content="hello", metadata={})
    stored = mm.store_record(record)

    assert stored is True
    assert mm.stm.get("unit-2") is not None
    assert "rkc" in record.metadata
    assert record.metadata["rkc"]["decision"] == "include"


def test_memory_manager_skips_excluded_record():
    rkc = ReflexiveKnowledgeCurriculum(enabled=True)
    mm = MemoryManager(rkc=rkc)

    record = MemoryRecord(id="unit-3", content="", metadata={})
    stored = mm.store_record(record)

    assert stored is False
    assert mm.stm.get("unit-3") is None
