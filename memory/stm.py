from typing import Any, Dict, List, Optional
from collections import OrderedDict
import sys
from memory.schemas import MemoryRecord


class ShortTermMemory:
    """
    High-quality, low-volume, volatile memory.

    Characteristics:
    - RAM-backed
    - Size-limited by bytes
    - No autonomous forgetting
    """

    def __init__(self, max_bytes: int):
        self.max_bytes = max_bytes
        self._store: OrderedDict[str, MemoryRecord] = OrderedDict()
        self._current_bytes = 0

    # ------------------------------------------------------------------
    # CORE OPERATIONS
    # ------------------------------------------------------------------

    def store_record(self, record: MemoryRecord) -> None:
        record.level = "stm"
        if record.id in self._store:
            self._remove(record.id)

        size = self._estimate_size(record)
        self._store[record.id] = record
        self._current_bytes += size
        self._store.move_to_end(record.id)

    def get(self, record_id: str) -> Optional[MemoryRecord]:
        record = self._store.get(record_id)
        if record is None:
            return None
        self._store.move_to_end(record_id)
        return record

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

        for record in self.select_for_migration(limit=len(self._store)):
            self.delete(record.id)
            if self._current_bytes <= self.max_bytes:
                break

    # ------------------------------------------------------------------
    # MIGRATION SUPPORT
    # ------------------------------------------------------------------

    def select_for_migration(self, limit: int = 10) -> List[MemoryRecord]:
        """
        Select least-recent, lowest-importance records.
        """

        candidates = sorted(
            self._store.values(),
            key=lambda r: (r.importance, r.created_at),
        )

        return candidates[:limit]

    # ------------------------------------------------------------------
    # METRICS
    # ------------------------------------------------------------------

    def fill_ratio(self) -> float:
        if self.max_bytes == 0:
            return 0.0
        return min(1.0, self._current_bytes / self.max_bytes)

    def stats(self) -> Dict[str, Any]:
        return {
            "items": len(self._store),
            "current_bytes": self._current_bytes,
            "max_bytes": self.max_bytes,
            "fill_ratio": round(self.fill_ratio(), 4),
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
        """
        Conservative recursive size estimate.
        """
        try:
            return sys.getsizeof(obj)
        except Exception:
            return 0

    # ------------------------------------------------------------------
    # Compatibility wrappers
    # ------------------------------------------------------------------

    def store(self, record: Dict[str, Any]) -> None:
        self.store_record(MemoryRecord.from_dict(record))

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
