from typing import Dict, List, Any


class Decomposer:
    """
    Decomposer splits a single reasoning step into smaller sub-steps
    if deeper reasoning is required.

    It is deterministic and stateless.
    """

    def __init__(self, thinking_mode: str = "adaptive"):
        """
        thinking_mode:
        - fast      → minimal or no decomposition
        - deep      → always decompose when possible
        - adaptive  → decompose only for complex actions
        """
        self.thinking_mode = thinking_mode

    # -------------------------------------------------------------

    def decompose(self, step: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Decompose a single step into substeps if applicable.

        Returns a list of steps (length >= 1).
        """

        action = step.get("action")
        description = step.get("description", "")

        if not self._should_decompose(action):
            return [step]

        substeps = self._generate_substeps(action, description)

        if not substeps:
            return [step]

        return substeps

    # -------------------------------------------------------------

    def _should_decompose(self, action: str) -> bool:
        if self.thinking_mode == "fast":
            return False

        if self.thinking_mode == "deep":
            return True

        # adaptive
        return action in {
            "analyze",
            "evaluate",
            "compare",
            "structure",
            "suggest",
            "document",
        }

    # -------------------------------------------------------------

    def _generate_substeps(self, action: str, base_description: str) -> List[Dict[str, Any]]:
        templates = {
            "analyze": [
                "Identify the core problem",
                "List assumptions",
                "Identify constraints and unknowns",
            ],
            "evaluate": [
                "List possible options",
                "Define evaluation criteria",
                "Weigh options against criteria",
            ],
            "compare": [
                "Identify comparison candidates",
                "Highlight key differences",
                "Summarize comparison outcome",
            ],
            "structure": [
                "Group related elements",
                "Define hierarchy or order",
                "Create a clear representation",
            ],
            "suggest": [
                "Synthesize findings",
                "Formulate a concise recommendation",
            ],
            "document": [
                "Draft raw content",
                "Organize content structure",
                "Refine and finalize wording",
            ],
        }

        if action not in templates:
            return []

        substeps: List[Dict[str, Any]] = []
        for idx, desc in enumerate(templates[action], start=1):
            substeps.append(
                {
                    "id": f"{action}.{idx}",
                    "action": action,
                    "description": desc,
                    "parent_description": base_description,
                }
            )

        return substeps


def decompose_task(task: str) -> List[str]:
    """
    Deterministic, non-agentic task decomposition.
    """
    return [
        "Identify components",
        "List constraints",
        "Outline data flow",
    ]
