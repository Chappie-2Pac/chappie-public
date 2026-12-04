from typing import Dict, Optional
from dataclasses import dataclass


@dataclass
class ArtifactVersion:
    """
    Represents a version relationship between artifacts.
    """

    artifact_id: str
    version: int
    parent_version: Optional[int] = None
    parent_artifact_id: Optional[str] = None
    change_summary: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "artifact_id": self.artifact_id,
            "version": self.version,
            "parent_version": self.parent_version,
            "parent_artifact_id": self.parent_artifact_id,
            "change_summary": self.change_summary,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ArtifactVersion":
        return cls(
            artifact_id=data["artifact_id"],
            version=data["version"],
            parent_version=data.get("parent_version"),
            parent_artifact_id=data.get("parent_artifact_id"),
            change_summary=data.get("change_summary"),
        )


class VersionChain:
    """
    Manages linear or branched version histories for artifacts.
    """

    def __init__(self):
        self._versions: Dict[str, Dict[int, ArtifactVersion]] = {}

    # -----------------------------------------------------

    def add_version(
        self,
        artifact_id: str,
        version: int,
        parent_version: Optional[int] = None,
        parent_artifact_id: Optional[str] = None,
        change_summary: Optional[str] = None,
    ) -> ArtifactVersion:
        artifact_versions = self._versions.setdefault(artifact_id, {})

        if version in artifact_versions:
            raise ValueError(
                f"Version {version} already exists for artifact {artifact_id}"
            )

        version_obj = ArtifactVersion(
            artifact_id=artifact_id,
            version=version,
            parent_version=parent_version,
            parent_artifact_id=parent_artifact_id,
            change_summary=change_summary,
        )

        artifact_versions[version] = version_obj
        return version_obj

    # -----------------------------------------------------

    def get_version(
        self, artifact_id: str, version: int
    ) -> Optional[ArtifactVersion]:
        return self._versions.get(artifact_id, {}).get(version)

    def get_latest_version(self, artifact_id: str) -> Optional[ArtifactVersion]:
        versions = self._versions.get(artifact_id)
        if not versions:
            return None
        return versions[max(versions.keys())]

    # -----------------------------------------------------

    def get_lineage(self, artifact_id: str, version: int) -> Dict[int, ArtifactVersion]:
        """
        Returns the lineage from the given version backwards.
        """
        lineage: Dict[int, ArtifactVersion] = {}
        current = self.get_version(artifact_id, version)

        while current:
            lineage[current.version] = current
            if current.parent_version is None:
                break
            current = self.get_version(artifact_id, current.parent_version)

        return lineage
