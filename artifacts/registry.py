import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional


class Artifact:
    """
    Immutable representation of a generated artifact.
    """

    def __init__(
        self,
        artifact_type: str,
        content: Dict[str, Any],
        source: str,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.id: str = str(uuid.uuid4())
        self.type: str = artifact_type
        self.source: str = source
        self.created_at: str = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        self.content: Dict[str, Any] = content
        self.metadata: Dict[str, Any] = metadata or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "source": self.source,
            "created_at": self.created_at,
            "content": self.content,
            "metadata": self.metadata,
        }


class ArtifactRegistry:
    """
    In-memory registry for artifacts.
    Persistence is handled elsewhere.
    """

    def __init__(self):
        self._artifacts: Dict[str, Artifact] = {}

    # -----------------------------------------------------

    def register(self, artifact: Artifact) -> None:
        self._artifacts[artifact.id] = artifact

    def get(self, artifact_id: str) -> Optional[Artifact]:
        return self._artifacts.get(artifact_id)

    def list_all(self) -> List[Artifact]:
        return list(self._artifacts.values())

    def list_by_type(self, artifact_type: str) -> List[Artifact]:
        return [
            artifact
            for artifact in self._artifacts.values()
            if artifact.type == artifact_type
        ]

    def list_by_source(self, source: str) -> List[Artifact]:
        return [
            artifact
            for artifact in self._artifacts.values()
            if artifact.source == source
        ]

    # -----------------------------------------------------

    def export_snapshot(self) -> List[Dict[str, Any]]:
        """
        Exports all artifacts as serializable dictionaries.
        """
        return [artifact.to_dict() for artifact in self._artifacts.values()]

    def clear(self) -> None:
        """
        Clears the registry. Must be explicitly called.
        """
        self._artifacts.clear()
