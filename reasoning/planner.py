from dataclasses import dataclass, field
from typing import Dict, List, Any
import uuid


@dataclass
class Plan:
    """
    Minimal plan container for deterministic reasoning steps.
    """

    steps: List[str] = field(default_factory=list)


class Planner:
    """
    The Planner is responsible for turning a high-level goal
    into an ordered, structured plan.

    It does NOT execute anything.
    It does NOT access memory.
    It does NOT call an LLM.

    It only structures intent.
    """

    def __init__(self, allowed_capabilities: List[str]):
        self.allowed_capabilities = allowed_capabilities

    def create_plan(self, goal: str, context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """
        Create a structured plan from a goal.

        Parameters:
        - goal: High-level user or system goal
        - context: Optional metadata (project, urgency, mode, etc.)

        Returns:
        A plan dictionary.
        """

        context = context or {}

        steps = self._derive_steps(goal)

        plan = {
            "plan_id": str(uuid.uuid4()),
            "goal": goal,
            "steps": steps,
            "meta": {
                "context": context,
                "capabilities_used": list({step["action"] for step in steps}),
            },
            "confidence": self._estimate_confidence(steps),
        }

        return plan

    # ------------------------------------------------------------------

    def _derive_steps(self, goal: str) -> List[Dict[str, Any]]:
        """
        Very conservative first heuristic.

        This is intentionally simple.
        Intelligence will come from decomposition + verifier.
        """

        steps: List[Dict[str, Any]] = []

        # Baseline reasoning flow
        baseline_flow = [
            ("analyze", "Analyze the problem and constraints"),
            ("structure", "Structure the information and possible approaches"),
            ("evaluate", "Evaluate possible solutions"),
            ("suggest", "Formulate a clear recommendation"),
        ]

        step_id = 1
        for action, description in baseline_flow:
            if action in self.allowed_capabilities:
                steps.append(
                    {
                        "id": step_id,
                        "action": action,
                        "description": description,
                    }
                )
                step_id += 1

        return steps

    # ------------------------------------------------------------------

    def _estimate_confidence(self, steps: List[Dict[str, Any]]) -> float:
        """
        Rough heuristic confidence score.
        Will be refined later by verifier feedback.
        """

        if not steps:
            return 0.0

        coverage = len(steps) / max(len(self.allowed_capabilities), 1)
        return round(min(0.95, 0.4 + coverage * 0.5), 2)
