from typing import Any, Dict, List, Optional
import sys
from memory.schemas import MemoryRecord


class LongTermMemory:
    """
    Persistent knowledge store.

    Characteristics:
    - Disk-backed
    - Very large capacity
    - Immutable by default
    - Version-aware
    """

    def __init__(self, max_bytes: Optional[int] = None):
        self.max_bytes = max_bytes
        self._store: Dict[str, MemoryRecord] = {}
        self._current_bytes = 0

    # ------------------------------------------------------------------
    # CORE OPERATIONS
    # ------------------------------------------------------------------

    def store_record(self, record: MemoryRecord) -> None:
        record.level = "ltm"
        if record.id in self._store:
            self._remove(record.id)
        size = self._estimate_size(record)
        self._store[record.id] = record
        self._current_bytes += size

    def get(self, record_id: str) -> Optional[MemoryRecord]:
        return self._store.get(record_id)

    def delete(self, record_id: str) -> None:
        self._remove(record_id)

    def get_all(self) -> List[MemoryRecord]:
        return list(self._store.values())

    def list(self, tags: Optional[List[str]] = None) -> List[MemoryRecord]:
        records = self.get_all()
        if not tags:
            return records
        return [
            r for r in records
            if set(tags).issubset(set(r.tags))
        ]

    # ------------------------------------------------------------------
    # VERSIONING SUPPORT
    # ------------------------------------------------------------------

    def supersede(self, old_id: str, new_record: MemoryRecord) -> str:
        """
        Create a new version that supersedes an existing one.
        """
        new_record.supersedes = old_id
        self.store_record(new_record)
        return new_record.id

    # ------------------------------------------------------------------
    # METRICS
    # ------------------------------------------------------------------

    def stats(self) -> Dict[str, Any]:
        return {
            "items": len(self._store),
            "current_bytes": self._current_bytes,
            "max_bytes": self.max_bytes,
        }

    # ------------------------------------------------------------------
    # INTERNALS
    # ------------------------------------------------------------------

    def _remove(self, record_id: str) -> None:
        record = self._store.pop(record_id, None)
        if record is None:
            return
        self._current_bytes -= self._estimate_size(record)

    def _estimate_size(self, obj: Any) -> int:
        try:
            return sys.getsizeof(obj)
        except Exception:
            return 0

    # ------------------------------------------------------------------
    # Compatibility wrappers
    # ------------------------------------------------------------------

    def store(self, record: Dict[str, Any]) -> str:
        converted = MemoryRecord.from_dict(record)
        self.store_record(converted)
        return converted.id

    def retrieve(self, record_id: str) -> Optional[Any]:
        record = self.get(record_id)
        if record is None:
            return None
        return record.content

    def retrieve_full(self, record_id: str) -> Optional[Dict[str, Any]]:
        record = self.get(record_id)
        if record is None:
            return None
        return record.to_dict()
