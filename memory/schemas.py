from typing import Any, Dict, List, Optional, Literal
from dataclasses import dataclass, field
from datetime import datetime, timezone
import uuid


MemoryLevel = Literal["stm", "mtm", "ltm"]


# ---------------------------------------------------------------------
# BASE SCHEMA
# ---------------------------------------------------------------------

@dataclass
class MemoryRecord:
    """
    Canonical memory record shared across STM, MTM, LTM.
    """

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    content: Any = None
    importance: float = 0.5
    metadata: Dict[str, Any] = field(default_factory=dict)

    level: MemoryLevel = "stm"
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
    )
    updated_at: Optional[str] = None
    source: str = "unknown"
    tags: List[str] = field(default_factory=list)
    confidence: float = 0.5  # epistemic confidence
    context: Dict[str, Any] = field(default_factory=dict)
    supersedes: Optional[str] = None

    # -----------------------------------------------------------------
    # UTILITIES
    # -----------------------------------------------------------------

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()

    def promote(self, new_level: MemoryLevel) -> None:
        self.level = new_level
        self.touch()

    @property
    def key(self) -> str:
        return self.id

    @property
    def value(self) -> Any:
        return self.content

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "content": self.content,
            "importance": self.importance,
            "metadata": self.metadata,
            "level": self.level,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "source": self.source,
            "tags": self.tags,
            "confidence": self.confidence,
            "context": self.context,
            "supersedes": self.supersedes,
        }

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "MemoryRecord":
        return MemoryRecord(
            id=data.get("id") or data.get("key", str(uuid.uuid4())),
            content=data.get("content", data.get("value")),
            importance=float(data.get("importance", 0.5)),
            metadata=data.get("metadata", data.get("meta", {})),
            level=data.get("level", "stm"),
            created_at=data.get(
                "created_at",
                datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            ),
            updated_at=data.get("updated_at"),
            source=data.get("source", "unknown"),
            tags=data.get("tags", []),
            confidence=float(data.get("confidence", 0.5)),
            context=data.get("context", {}),
            supersedes=data.get("supersedes"),
        )


# ---------------------------------------------------------------------
# PROMOTION POLICY HINTS (NOT LOGIC)
# ---------------------------------------------------------------------

PROMOTION_HINTS = {
    "stm_to_mtm": {
        "min_importance": 0.4,
        "min_confidence": 0.4,
    },
    "mtm_to_ltm": {
        "min_importance": 0.7,
        "min_confidence": 0.7,
    },
}
