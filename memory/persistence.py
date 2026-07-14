import json
from pathlib import Path
from typing import List, Optional

from memory.schemas import MemoryRecord, MemoryLevel


# ---------------------------------------------------------------------
# STORAGE ROOT
# ---------------------------------------------------------------------

STORAGE_ROOT = Path("storage")

LEVEL_DIRS = {
    "stm": STORAGE_ROOT / "stm",
    "mtm": STORAGE_ROOT / "mtm",
    "ltm": STORAGE_ROOT / "ltm",
}


# ---------------------------------------------------------------------
# INITIALIZATION
# ---------------------------------------------------------------------

def ensure_storage_dirs() -> None:
    """
    Ensure that all storage directories exist.
    """
    for path in LEVEL_DIRS.values():
        path.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------
# PATH RESOLUTION
# ---------------------------------------------------------------------

def _record_path(level: MemoryLevel, record_id: str) -> Path:
    if level not in LEVEL_DIRS:
        raise ValueError(f"Unknown memory level: {level}")
    return LEVEL_DIRS[level] / f"{record_id}.json"


# ---------------------------------------------------------------------
# SAVE / LOAD
# ---------------------------------------------------------------------

def save_record(record: MemoryRecord) -> None:
    """
    Persist a MemoryRecord to disk.
    """
    ensure_storage_dirs()

    path = _record_path(record.level, record.id)
    with path.open("w", encoding="utf-8") as f:
        json.dump(record.to_dict(), f, ensure_ascii=False, indent=2)


def load_record(level: MemoryLevel, record_id: str) -> Optional[MemoryRecord]:
    """
    Load a single MemoryRecord by key.
    """
    path = _record_path(level, record_id)
    if not path.exists():
        return None

    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
        return MemoryRecord.from_dict(data)


# ---------------------------------------------------------------------
# BULK OPERATIONS
# ---------------------------------------------------------------------

def load_all(level: MemoryLevel) -> List[MemoryRecord]:
    """
    Load all MemoryRecords of a given level.
    """
    ensure_storage_dirs()

    records: List[MemoryRecord] = []
    directory = LEVEL_DIRS[level]

    for file in directory.glob("*.json"):
        try:
            with file.open("r", encoding="utf-8") as f:
                data = json.load(f)
                records.append(MemoryRecord.from_dict(data))
        except Exception:
            # Corrupted memory entries are ignored, not fatal
            continue

    return records


def delete_record(level: MemoryLevel, record_id: str) -> bool:
    """
    Delete a MemoryRecord from disk.
    """
    path = _record_path(level, record_id)
    if path.exists():
        path.unlink()
        return True
    return False


# ---------------------------------------------------------------------
# MIGRATION SUPPORT
# ---------------------------------------------------------------------

def move_record(record: MemoryRecord, new_level: MemoryLevel) -> None:
    """
    Move a record between memory levels (STM → MTM → LTM).
    """
    old_path = _record_path(record.level, record.id)

    record.promote(new_level)
    new_path = _record_path(record.level, record.id)

    ensure_storage_dirs()

    if old_path.exists():
        old_path.unlink()

    with new_path.open("w", encoding="utf-8") as f:
        json.dump(record.to_dict(), f, ensure_ascii=False, indent=2)
