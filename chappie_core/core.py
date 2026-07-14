from pathlib import Path
from typing import Any, Dict, Optional

from chappie_core.config import ChappieConfig
from chappie_core.constraints import ConstraintKernel
from chappie_core.self_description import get_self_description
from chappie_core.lifecycle import LifecycleManager
from chappie_core.execution_pipeline import ExecutionPipeline
from memory.memory_manager import MemoryManager


class ChappieCore:
    """
    Zentrale Orchestrierungseinheit von Chappie.

    - hält keine eigenen Ziele
    - trifft keine autonomen Entscheidungen
    - koordiniert Module unter festen Constraints
    """

    def __init__(
        self,
        config: ChappieConfig,
        constraints: ConstraintKernel,
        self_description: Optional[Dict[str, Any]] = None,
        lifecycle: Optional[LifecycleManager] = None,
        memory_manager: Optional[MemoryManager] = None,
        artifact_dir: Optional[Path | str] = None,
    ) -> None:
        self.config = config
        self.constraints = constraints
        self.self_description = self_description or get_self_description()
        self.lifecycle = lifecycle or LifecycleManager()
        self.execution_pipeline = ExecutionPipeline(
            config=config,
            constraints=constraints,
            memory_manager=memory_manager,
            artifact_dir=artifact_dir,
        )
        self.memory_manager = self.execution_pipeline.memory_manager

        self._initialized: bool = False

    # -------------------------
    # Lifecycle
    # -------------------------

    def initialize(self) -> None:
        """
        Bringt Chappie in einen lauffähigen Zustand.
        """
        if self._initialized:
            return

        self.constraints.validate_startup()
        self.lifecycle.on_initialize()

        self._initialized = True

    def shutdown(self) -> None:
        """
        Kontrolliertes Herunterfahren.
        """
        if not self._initialized:
            return

        self.lifecycle.on_shutdown()
        self._initialized = False

    # -------------------------
    # Execution Interface
    # -------------------------

    def execute(
        self,
        instruction: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Führt eine externe Anweisung aus.

        - keine Zielbildung
        - kein Eigeninteresse
        - immer constraint-validiert
        """

        if not self._initialized:
            raise RuntimeError("ChappieCore ist nicht initialisiert.")

        context = context or {}
        self.lifecycle.on_execute_start(instruction)

        try:
            result = self.execution_pipeline.execute(instruction, context)
        except Exception as exc:
            result = {
                "instruction": instruction,
                "context": context,
                "status": "error",
                "notes": [str(exc)],
            }

        self.lifecycle.on_execute_end(instruction, result)

        return result

    # -------------------------
    # Introspection
    # -------------------------

    def describe(self) -> Dict[str, Any]:
        """
        Liefert eine strukturierte Selbstbeschreibung
        (ohne Ich, ohne Motivation).
        """
        config_dict = (
            self.config.model_dump()
            if hasattr(self.config, "model_dump")
            else self.config.dict()
        )

        return {
            "config": config_dict,
            "constraints": self.constraints.describe(),
            "self_description": self.self_description,
            "initialized": self._initialized,
        }
