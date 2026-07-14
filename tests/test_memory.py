import uuid

from memory.memory_manager import MemoryManager
from memory.schemas import MemoryRecord


def create_test_record(text: str, importance: float) -> MemoryRecord:
    return MemoryRecord(
        id=str(uuid.uuid4()),
        content=text,
        importance=importance,
        metadata={"source": "unit_test"},
    )


def test_stm_store_and_retrieve():
    mm = MemoryManager()

    record = create_test_record(
        text="Short term thought",
        importance=0.3,
    )

    mm.stm.store_record(record)

    retrieved = mm.stm.get(record.id)

    assert retrieved is not None
    assert retrieved.content == record.content
    assert retrieved.importance == record.importance


def test_mtm_store_and_retrieve():
    mm = MemoryManager()

    record = create_test_record(
        text="Mid term insight",
        importance=0.7,
    )

    mm.mtm.store_record(record)

    retrieved = mm.mtm.get(record.id)

    assert retrieved is not None
    assert retrieved.content == record.content
    assert retrieved.importance == 0.7


def test_ltm_store_and_retrieve():
    mm = MemoryManager()

    record = create_test_record(
        text="Long term knowledge",
        importance=0.95,
    )

    mm.ltm.store_record(record)

    retrieved = mm.ltm.get(record.id)

    assert retrieved is not None
    assert retrieved.content == record.content
    assert retrieved.importance >= 0.9


def test_stm_to_mtm_manual_transfer():
    mm = MemoryManager()

    record = create_test_record(
        text="Important short term idea",
        importance=0.8,
    )

    mm.stm.store_record(record)

    # simulate migration
    mm.mtm.store_record(record)
    mm.stm.delete(record.id)

    assert mm.stm.get(record.id) is None
    assert mm.mtm.get(record.id) is not None


def test_memory_manager_integrity():
    mm = MemoryManager()

    records = [
        create_test_record("low", 0.2),
        create_test_record("mid", 0.6),
        create_test_record("high", 0.95),
    ]

    mm.stm.store_record(records[0])
    mm.mtm.store_record(records[1])
    mm.ltm.store_record(records[2])

    assert mm.stm.get(records[0].id).content == "low"
    assert mm.mtm.get(records[1].id).content == "mid"
    assert mm.ltm.get(records[2].id).content == "high"
