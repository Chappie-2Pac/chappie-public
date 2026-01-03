from pathlib import Path
from typing import Any, Dict, List, Optional

from chappie_core.config import ChappieConfig
from memory.memory_manager import MemoryManager
from memory.schemas import MemoryRecord
from reasoning.rkc import ReflexiveKnowledgeCurriculum
from artifacts.artifact import Artifact
from artifacts.persistence import save_artifact
from workflows.workflow_base import WorkflowBase, WorkflowState


class RKCCurationWorkflow(WorkflowBase):
    """
    Minimal RKC workflow to evaluate and store knowledge units.
    """

    def __init__(
        self,
        name: str,
        metadata: Optional[Dict[str, Any]] = None,
        *,
        config: Optional[ChappieConfig] = None,
        memory_manager: Optional[MemoryManager] = None,
        rkc: Optional[ReflexiveKnowledgeCurriculum] = None,
        units: Optional[List[MemoryRecord]] = None,
        save_artifacts: Optional[bool] = None,
        artifact_dir: Optional[Path] = None,
    ) -> None:
        super().__init__(name=name, metadata=metadata)

        self.config = config or ChappieConfig()
        self.rkc = rkc or ReflexiveKnowledgeCurriculum(
            enabled=self.config.rkc.enabled,
            version=self.config.rkc.version,
            min_quality=self.config.rkc.min_quality,
            min_engineering_value=self.config.rkc.min_engineering_value,
            min_curriculum_level=self.config.rkc.min_curriculum_level,
            max_curriculum_level=self.config.rkc.max_curriculum_level,
            require_human_review=self.config.rkc.require_human_review,
            capture_decisions=self.config.rkc.capture_decisions,
        )
        self.memory = memory_manager or MemoryManager.from_config(self.config, rkc=self.rkc)
        self.save_artifacts = (
            self.config.rkc.save_artifacts if save_artifacts is None else save_artifacts
        )
        self.artifact_dir = (
            Path(self.config.rkc.artifact_dir)
            if artifact_dir is None
            else Path(artifact_dir)
        )

        self.context.setdefault("queue", [])
        self.context.setdefault("results", [])
        self.context.setdefault("summary", {})

        if units:
            self.enqueue_units(units)

    def enqueue_units(self, units: List[MemoryRecord]) -> None:
        self.context["queue"].extend(units)

    def add_unit(
        self,
        unit_id: str,
        content: Any,
        *,
        metadata: Optional[Dict[str, Any]] = None,
        importance: float = 0.5,
    ) -> None:
        record = MemoryRecord(
            id=unit_id,
            content=content,
            importance=importance,
            metadata=metadata or {},
        )
        self.context["queue"].append(record)

    def step(self) -> None:
        if self.state != WorkflowState.RUNNING:
            raise RuntimeError(f"Cannot step workflow in state: {self.state}")

        queue: List[MemoryRecord] = self.context.get("queue", [])
        if not queue:
            self.complete()
            return

        record = queue.pop(0)
        stored = self.memory.store_record(record)
        decision = record.metadata.get("rkc", {}).get("decision", "unreviewed")

        self.context["results"].append(
            {
                "unit_id": record.id,
                "decision": decision,
                "stored": stored,
                "metadata": record.metadata,
            }
        )

        if not queue:
            self.complete()

    def on_complete(self) -> None:
        summary = self.summarize()
        self.context["summary"] = summary

        if not self.save_artifacts:
            return

        artifact = Artifact(
            artifact_type="rkc_curation_report",
            content={
                "summary": summary,
                "results": self.context["results"],
            },
            source=self.name,
            metadata={
                "rkc_version": self.rkc.version,
                "policy": {
                    "min_quality": self.rkc.min_quality,
                    "min_engineering_value": self.rkc.min_engineering_value,
                    "min_curriculum_level": self.rkc.min_curriculum_level,
                    "max_curriculum_level": self.rkc.max_curriculum_level,
                },
            },
        )

        artifact_path = save_artifact(artifact, root=self.artifact_dir)
        self.context["artifact_path"] = str(artifact_path)

    def summarize(self) -> Dict[str, int]:
        results = self.context.get("results", [])
        counts = {
            "total": len(results),
            "include": 0,
            "exclude": 0,
            "review": 0,
            "unreviewed": 0,
        }

        for item in results:
            decision = item.get("decision", "unreviewed")
            if decision not in counts:
                counts["unreviewed"] += 1
                continue
            if decision != "total":
                counts[decision] += 1

        return counts
