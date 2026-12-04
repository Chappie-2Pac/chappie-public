from typing import Any, Dict, Optional
from datetime import datetime, timezone
import json
from pathlib import Path

from .stm import ShortTermMemory
from .mtm import MidTermMemory
from .ltm import LongTermMemory
from .schemas import MemoryRecord
from . import persistence as memory_persistence
from reasoning.rkc import ReflexiveKnowledgeCurriculum, RKCDecision


class MemoryManager:
    """
    Central coordinator for Chappie's memory system.

    Rules:
    - No memory writes bypass this manager
    - No autonomous memory migration
    - No implicit forgetting
    """

    def __init__(
        self,
        stm: Optional[ShortTermMemory] = None,
        mtm: Optional[MidTermMemory] = None,
        ltm: Optional[LongTermMemory] = None,
        rkc: Optional[ReflexiveKnowledgeCurriculum] = None,
        stm_max_bytes: int = 5 * 1024 * 1024 * 1024,   # 5 GB
        mtm_max_bytes: int = 200 * 1024 * 1024 * 1024, # 200 GB (disk-based)
        ltm_max_bytes: Optional[int] = None,
        persist: bool = False,
        load_persisted: bool = False,
    ):
        self.stm = stm or ShortTermMemory(max_bytes=stm_max_bytes)
        self.mtm = mtm or MidTermMemory(max_bytes=mtm_max_bytes)
        self.ltm = ltm or LongTermMemory(max_bytes=ltm_max_bytes)
        self.rkc = rkc
        self.persist = persist
        self._persistence = memory_persistence if persist else None

        self.created_at = datetime.now(timezone.utc).replace(tzinfo=None)
        if self.persist and load_persisted:
            self._load_persisted_records()

    @classmethod
    def from_config(
        cls,
        config: "ChappieConfig",
        *,
        rkc: Optional[ReflexiveKnowledgeCurriculum] = None,
        load_persisted: bool = False,
    ) -> "MemoryManager":
        policy = config.memory_policy
        stm_max_bytes = int(policy.short_term_max_gb * 1024 * 1024 * 1024)
        mtm_max_bytes = int(policy.medium_term_max_gb * 1024 * 1024 * 1024)
        ltm_max_bytes = int(policy.long_term_max_gb * 1024 * 1024 * 1024)
        return cls(
            rkc=rkc,
            stm_max_bytes=stm_max_bytes,
            mtm_max_bytes=mtm_max_bytes,
            ltm_max_bytes=ltm_max_bytes,
            persist=policy.persistence_required,
            load_persisted=policy.load_persisted_on_start or load_persisted,
        )

    # ------------------------------------------------------------------
    # WRITE PATH
    # ------------------------------------------------------------------

    def write(
        self,
        key: str,
        value: Any,
        metadata: Optional[Dict[str, Any]] = None,
        importance: float = 0.5
    ) -> MemoryRecord:
        """
        Write memory through controlled routing.

        importance: 0.0 – 1.0
        """

        record = MemoryRecord(
            id=key,
            content=value,
            importance=importance,
            metadata=metadata or {},
        )

        self.store_record(record)
        return record

    def store_record(self, record: MemoryRecord) -> bool:
        """
        Store a fully-formed memory record through the managed pipeline.
        """
        decision = self.curate_record(record)
        if decision is not None and decision.decision == "exclude":
            return False

        self.stm.store_record(record)
        self._persist_save(record)
        self._evaluate_migration(record)
        return True

    def curate_record(self, record: MemoryRecord) -> Optional[RKCDecision]:
        """
        Apply RKC evaluation and attach decision metadata if enabled.
        """
        if not self.rkc or not self.rkc.enabled:
            return None

        decision = self.rkc.evaluate_unit(
            unit_id=record.id,
            content=str(record.content),
            context=record.metadata,
        )
        if self.rkc.capture_decisions:
            record.metadata["rkc"] = decision.to_dict()
        return decision

    # ------------------------------------------------------------------
    # READ PATH
    # ------------------------------------------------------------------

    def read(self, key: str) -> Optional[Any]:
        """
        Deterministic read order: STM → MTM → LTM
        """

        record = self.read_record(key)
        if record is None:
            return None
        return record.content

    def read_record(self, key: str) -> Optional[MemoryRecord]:
        """
        Return the first matching MemoryRecord across layers.
        """
        for layer in (self.stm, self.mtm, self.ltm):
            record = layer.get(key)
            if record is not None:
                return record
        return None

    # ------------------------------------------------------------------
    # MIGRATION LOGIC
    # ------------------------------------------------------------------

    def _evaluate_migration(self, record: MemoryRecord) -> None:
        """
        Decide if and how memory should migrate.
        This is heuristic but deterministic.
        """

        stm_fill = self.stm.fill_ratio()  # 0.0 – 1.0
        importance = record.importance

        # STM → MTM (soft threshold)
        if stm_fill > 0.6 or importance > 0.7:
            self._migrate_stm_to_mtm()

        # MTM → LTM (only explicitly valuable data)
        if importance > 0.9:
            self._migrate_mtm_to_ltm(record.id)

    def _migrate_stm_to_mtm(self) -> None:
        """
        Move least-recent / least-important STM entries to MTM.
        """

        candidates = self.stm.select_for_migration()
        for record in candidates:
            old_level = record.level
            self.mtm.store_record(record)
            self._persist_move(old_level, record)
            self.stm.delete(record.id)

    def _migrate_mtm_to_ltm(self, key: str) -> None:
        """
        Promote a specific memory to long-term storage.
        """

        record = self.mtm.get(key)
        if record is None:
            return

        old_level = record.level
        self.ltm.store_record(record)
        self._persist_move(old_level, record)
        self.mtm.delete(key)

    # ------------------------------------------------------------------
    # PERSISTENCE
    # ------------------------------------------------------------------

    def _persist_save(self, record: MemoryRecord) -> None:
        if not self._persistence:
            return
        self._persistence.save_record(record)

    def _persist_move(self, old_level: str, record: MemoryRecord) -> None:
        if not self._persistence:
            return
        self._persistence.delete_record(old_level, record.id)
        self._persistence.save_record(record)

    def _load_persisted_records(self) -> None:
        if not self._persistence:
            return
        for record in self._persistence.load_all("stm"):
            self.stm.store_record(record)
        for record in self._persistence.load_all("mtm"):
            self.mtm.store_record(record)
        for record in self._persistence.load_all("ltm"):
            self.ltm.store_record(record)

    def load_persisted(self) -> None:
        self._load_persisted_records()


    # ------------------------------------------------------------------
    # INTROSPECTION (READ-ONLY)
    # ------------------------------------------------------------------

    def stats(self) -> Dict[str, Any]:
        """
        Exposes memory health without exposing contents.
        """

        return {
            "created_at": self.created_at.isoformat(),
            "stm": self.stm.stats(),
            "mtm": self.mtm.stats(),
            "ltm": self.ltm.stats(),
        }

    def shutdown(self) -> Dict[str, Any]:
        """
        Persist a small, non-sensitive snapshot for resume/debugging.
        """
        stats = self.stats()
        snapshot = {
            "timestamp": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            "persist_enabled": bool(self.persist),
            "stats": stats,
        }
        path = Path("storage") / "memory_snapshot.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snapshot, ensure_ascii=True, indent=2), encoding="utf-8")
        return {"snapshot_path": str(path), "persist_enabled": bool(self.persist)}

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        levels: Optional[list[str]] = None,
        min_score: float = 0.1,
    ) -> list[Dict[str, Any]]:
        from .retrieval import search_memory

        return search_memory(
            stm=self.stm.get_all(),
            mtm=self.mtm.get_all(),
            ltm=self.ltm.get_all(),
            query=query,
            limit=limit,
            levels=levels,
            min_score=min_score,
        )
