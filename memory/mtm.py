from typing import Any, Dict, List, Optional
import sys
from memory.schemas import MemoryRecord


class MidTermMemory:
    """
    Stabilizing memory layer between STM and LTM.

    Characteristics:
    - Medium latency
    - Medium volume
    - Disk-backed
    - Structured records
    """

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self._store: Dict[str, MemoryRecord] = {}
        self._current_bytes = 0

    # ------------------------------------------------------------------
    # CORE OPERATIONS
    # ------------------------------------------------------------------

    def store_record(self, record: MemoryRecord) -> None:
        record.level = "mtm"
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

    def current_size_mb(self) -> float:
        return round(self._current_bytes / (1024 * 1024), 4)

    def compact(self) -> None:
        if self.max_bytes <= 0:
            return
        if self._current_bytes <= self.max_bytes:
            return

        for record in self.select_for_long_term(limit=len(self._store)):
            self.delete(record.id)
            if self._current_bytes <= self.max_bytes:
                break

    # ------------------------------------------------------------------
    # MIGRATION SUPPORT
    # ------------------------------------------------------------------

    def select_for_long_term(self, limit: int = 10) -> List[MemoryRecord]:
        """
        Select records suitable for LTM promotion.
        """

        records = self.get_all()
        scored = sorted(
            records,
            key=lambda r: (-r.importance, r.created_at),
        )
        return scored[:limit]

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
