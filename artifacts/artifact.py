import uuid
from datetime import datetime, timezone
from typing import Dict, Any, Optional


class Artifact:
    """
    Formal definition of an artifact.

    An artifact represents a concrete, inspectable result
    produced by Chappie (plans, documents, comparisons, etc.).
    """

    def __init__(
        self,
        artifact_type: str,
        content: Dict[str, Any],
        source: str,
        metadata: Optional[Dict[str, Any]] = None,
        artifact_id: Optional[str] = None,
        created_at: Optional[str] = None,
    ):
        self.id: str = artifact_id or str(uuid.uuid4())
        self.type: str = artifact_type
        self.source: str = source
        self.created_at: str = (
            created_at or datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        )
        self.content: Dict[str, Any] = content
        self.metadata: Dict[str, Any] = metadata or {}

    # -----------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "source": self.source,
            "created_at": self.created_at,
            "content": self.content,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Artifact":
        return cls(
            artifact_id=data.get("id"),
            artifact_type=data["type"],
            source=data["source"],
            created_at=data.get("created_at"),
            content=data.get("content", {}),
            metadata=data.get("metadata", {}),
        )

    # -----------------------------------------------------

    def summary(self) -> Dict[str, Any]:
        """
        Lightweight representation without full content.
        Useful for listings and UIs.
        """
        return {
            "id": self.id,
            "type": self.type,
            "source": self.source,
            "created_at": self.created_at,
        }
