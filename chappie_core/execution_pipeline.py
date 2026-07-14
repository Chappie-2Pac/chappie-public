from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from artifacts.artifact import Artifact
from artifacts.persistence import save_artifact
from chappie_core.config import ChappieConfig
from chappie_core.constraints import ConstraintKernel, ConstraintViolation
from memory.memory_manager import MemoryManager
from reasoning import Planner, Decomposer, Verifier
from reasoning.rkc import ReflexiveKnowledgeCurriculum


DEFAULT_ARTIFACT_DIR = Path("storage") / "artifacts"
DEFAULT_SOURCE = "chappie_core.execute"


def _build_rkc(config: ChappieConfig) -> ReflexiveKnowledgeCurriculum:
    policy = config.rkc
    return ReflexiveKnowledgeCurriculum(
        enabled=policy.enabled,
        version=policy.version,
        min_quality=policy.min_quality,
        min_engineering_value=policy.min_engineering_value,
        min_curriculum_level=policy.min_curriculum_level,
        max_curriculum_level=policy.max_curriculum_level,
        require_human_review=policy.require_human_review,
        capture_decisions=policy.capture_decisions,
    )


class ExecutionPipeline:
    """
    Deterministic execution pipeline.

    Coordinates constraints, reasoning, artifacts, and memory for a single request.
    """

    def __init__(
        self,
        config: ChappieConfig,
        constraints: ConstraintKernel,
        *,
        memory_manager: Optional[MemoryManager] = None,
        artifact_dir: Optional[Path | str] = None,
    ) -> None:
        self.config = config
        self.constraints = constraints
        self.policy = config.identity.execution_policy
        self.allowed_capabilities = list(config.identity.allowed_capabilities)
        self.artifact_root = Path(artifact_dir) if artifact_dir else DEFAULT_ARTIFACT_DIR

        if memory_manager is None:
            rkc = _build_rkc(config)
            memory_manager = MemoryManager.from_config(config, rkc=rkc)
        self.memory_manager = memory_manager

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def execute(
        self,
        instruction: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        execution_id = str(uuid.uuid4())
        context = dict(context or {})

        result: Dict[str, Any] = {
            "execution_id": execution_id,
            "instruction": instruction,
            "context": context,
            "status": "accepted",
            "plan": None,
            "steps": [],
            "verification": None,
            "artifacts": [],
            "notes": [],
        }

        try:
            self.constraints.validate_instruction(instruction, context)
        except ConstraintViolation as exc:
            result["status"] = "rejected"
            result["notes"].append(str(exc))
            return self._finalize(result)

        capability_errors = self._validate_capabilities(self.allowed_capabilities)
        if capability_errors:
            result["status"] = "rejected"
            result["notes"].extend(capability_errors)
            return self._finalize(result)

        if not self.allowed_capabilities:
            result["status"] = "rejected"
            result["notes"].append("No allowed capabilities configured.")
            return self._finalize(result)

        planner = Planner(self.allowed_capabilities)
        plan = planner.create_plan(goal=instruction, context=context)
        result["plan"] = plan

        steps = plan.get("steps", [])
        steps = self._decompose_steps(steps)
        result["steps"] = steps

        verifier = Verifier(self.allowed_capabilities)
        verification = verifier.verify(steps)
        result["verification"] = verification.to_dict()

        if not verification.valid:
            result["status"] = "needs_review"
            result["notes"].extend(verification.errors)

        if verification.warnings:
            result["notes"].extend(verification.warnings)

        return self._finalize(result)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _decompose_steps(self, steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not self.policy.allow_decomposition:
            return steps

        decomposer = Decomposer(thinking_mode=self.policy.thinking_mode)
        decomposed: List[Dict[str, Any]] = []
        for step in steps:
            decomposed.extend(decomposer.decompose(step))
        return decomposed

    def _validate_capabilities(self, capabilities: List[str]) -> List[str]:
        errors: List[str] = []
        for capability in capabilities:
            try:
                self.constraints.validate_capability(capability)
            except ConstraintViolation as exc:
                errors.append(str(exc))
        return errors

    def _finalize(self, result: Dict[str, Any]) -> Dict[str, Any]:
        if result["verification"] is None:
            errors = list(result["notes"]) or ["Execution aborted before planning."]
            result["verification"] = {
                "valid": False,
                "warnings": [],
                "errors": errors,
            }

        artifacts = self._save_artifacts(result)
        result["artifacts"] = artifacts
        self._store_memory(result, artifacts)
        return result

    def _save_artifacts(self, result: Dict[str, Any]) -> List[Dict[str, Any]]:
        refs: List[Dict[str, Any]] = []
        execution_id = result["execution_id"]
        instruction = result["instruction"]

        if result.get("plan") is not None:
            plan_artifact = Artifact(
                artifact_type="execution_plan",
                content=result["plan"],
                source=DEFAULT_SOURCE,
                metadata={
                    "execution_id": execution_id,
                    "instruction": instruction,
                },
            )
            plan_path = save_artifact(plan_artifact, root=self.artifact_root)
            refs.append(self._artifact_ref(plan_artifact, plan_path))

        summary_content = {
            "execution_id": execution_id,
            "instruction": instruction,
            "context": result.get("context", {}),
            "status": result["status"],
            "plan_id": (result["plan"] or {}).get("plan_id"),
            "step_count": len(result.get("steps") or []),
            "verification": result["verification"],
            "notes": result["notes"],
            "artifacts": refs,
        }

        summary_artifact = Artifact(
            artifact_type="execution_summary",
            content=summary_content,
            source=DEFAULT_SOURCE,
            metadata={
                "execution_id": execution_id,
                "status": result["status"],
            },
        )
        summary_path = save_artifact(summary_artifact, root=self.artifact_root)
        refs.append(self._artifact_ref(summary_artifact, summary_path))
        return refs

    @staticmethod
    def _artifact_ref(artifact: Artifact, path: Path) -> Dict[str, str]:
        return {
            "id": artifact.id,
            "type": artifact.type,
            "path": str(path),
        }

    def _store_memory(self, result: Dict[str, Any], artifacts: List[Dict[str, Any]]) -> None:
        if self.memory_manager is None:
            return

        status = result["status"]
        execution_id = result["execution_id"]
        memory_payload = {
            "execution_id": execution_id,
            "instruction": result["instruction"],
            "status": status,
            "plan_id": (result["plan"] or {}).get("plan_id"),
            "step_count": len(result.get("steps") or []),
            "verification": result["verification"],
            "artifact_ids": [artifact["id"] for artifact in artifacts],
            "artifact_paths": [artifact["path"] for artifact in artifacts],
        }

        importance = 0.6 if status == "accepted" else 0.4
        self.memory_manager.write(
            key=f"execution_{execution_id}",
            value=memory_payload,
            metadata={
                "execution_id": execution_id,
                "status": status,
                "artifact_ids": memory_payload["artifact_ids"],
            },
            importance=importance,
        )
