#!/usr/bin/env python3
"""
Chappie Memory Migration Script

Moves memory entries between STM, MTM and LTM
based on importance, size and age thresholds.
"""

from memory.memory_manager import MemoryManager
from memory.schemas import MemoryRecord


# --- Migration Policies ---

STM_TO_MTM_IMPORTANCE = 0.6
MTM_TO_LTM_IMPORTANCE = 0.85

STM_MAX_SIZE_MB = 5.0
MTM_MAX_SIZE_MB = 50.0


def migrate_stm_to_mtm(mm: MemoryManager) -> int:
    migrated = 0
    stm_records = mm.stm.get_all()

    for record in stm_records:
        if record.importance >= STM_TO_MTM_IMPORTANCE:
            mm.mtm.store_record(record)
            mm.stm.delete(record.id)
            migrated += 1

    return migrated


def migrate_mtm_to_ltm(mm: MemoryManager) -> int:
    migrated = 0
    mtm_records = mm.mtm.get_all()

    for record in mtm_records:
        if record.importance >= MTM_TO_LTM_IMPORTANCE:
            mm.ltm.store_record(record)
            mm.mtm.delete(record.id)
            migrated += 1

    return migrated


def enforce_size_limits(mm: MemoryManager) -> None:
    if mm.stm.current_size_mb() > STM_MAX_SIZE_MB:
        mm.stm.compact()

    if mm.mtm.current_size_mb() > MTM_MAX_SIZE_MB:
        mm.mtm.compact()


def run_migration() -> None:
    print("=== Chappie Memory Migration ===")

    mm = MemoryManager()

    stm_migrated = migrate_stm_to_mtm(mm)
    mtm_migrated = migrate_mtm_to_ltm(mm)

    enforce_size_limits(mm)

    print(f"STM → MTM migrated: {stm_migrated}")
    print(f"MTM → LTM migrated: {mtm_migrated}")
    print("Migration complete.")


if __name__ == "__main__":
    run_migration()
