from typing import Dict, Any, List


class ABComparisonResult:
    def __init__(
        self,
        summary: str,
        strengths_a: List[str],
        strengths_b: List[str],
        weaknesses_a: List[str],
        weaknesses_b: List[str],
        neutral_observations: List[str],
    ):
        self.summary = summary
        self.strengths_a = strengths_a
        self.strengths_b = strengths_b
        self.weaknesses_a = weaknesses_a
        self.weaknesses_b = weaknesses_b
        self.neutral_observations = neutral_observations

    def to_dict(self) -> Dict[str, Any]:
        return {
            "summary": self.summary,
            "strengths_a": self.strengths_a,
            "strengths_b": self.strengths_b,
            "weaknesses_a": self.weaknesses_a,
            "weaknesses_b": self.weaknesses_b,
            "neutral_observations": self.neutral_observations,
        }


class ABComparer:
    """
    Compares two reasoning artifacts or solutions (A and B)
    without making autonomous decisions.
    """

    # ---------------------------------------------------------

    def compare(self, a: Dict[str, Any], b: Dict[str, Any]) -> ABComparisonResult:
        strengths_a: List[str] = []
        strengths_b: List[str] = []
        weaknesses_a: List[str] = []
        weaknesses_b: List[str] = []
        neutral: List[str] = []

        # --- basic presence check
        if not a:
            weaknesses_a.append("Artifact A is empty or undefined.")
        if not b:
            weaknesses_b.append("Artifact B is empty or undefined.")

        # --- length / richness
        len_a = self._estimate_richness(a)
        len_b = self._estimate_richness(b)

        if len_a > len_b:
            strengths_a.append("More detailed or richer representation.")
            weaknesses_b.append("Less detailed compared to A.")
        elif len_b > len_a:
            strengths_b.append("More detailed or richer representation.")
            weaknesses_a.append("Less detailed compared to B.")
        else:
            neutral.append("Both artifacts have comparable level of detail.")

        # --- structure
        if self._is_well_structured(a):
            strengths_a.append("Well-structured and consistent format.")
        else:
            weaknesses_a.append("Structure may be inconsistent or unclear.")

        if self._is_well_structured(b):
            strengths_b.append("Well-structured and consistent format.")
        else:
            weaknesses_b.append("Structure may be inconsistent or unclear.")

        # --- clarity
        if self._is_clear(a):
            strengths_a.append("Clear and understandable content.")
        else:
            weaknesses_a.append("Potential clarity issues.")

        if self._is_clear(b):
            strengths_b.append("Clear and understandable content.")
        else:
            weaknesses_b.append("Potential clarity issues.")

        summary = (
            "A/B comparison completed. No autonomous preference was selected. "
            "Use strengths and weaknesses as input for external decision-making."
        )

        return ABComparisonResult(
            summary=summary,
            strengths_a=strengths_a,
            strengths_b=strengths_b,
            weaknesses_a=weaknesses_a,
            weaknesses_b=weaknesses_b,
            neutral_observations=neutral,
        )

    # ---------------------------------------------------------
    # Helper methods (deterministic heuristics)
    # ---------------------------------------------------------

    def _estimate_richness(self, artifact: Dict[str, Any]) -> int:
        """
        Estimates informational richness by counting keys and nested items.
        """
        if not isinstance(artifact, dict):
            return 0

        score = len(artifact)
        for value in artifact.values():
            if isinstance(value, list):
                score += len(value)
            elif isinstance(value, dict):
                score += len(value.keys())

        return score

    def _is_well_structured(self, artifact: Dict[str, Any]) -> bool:
        """
        Checks for basic structural sanity.
        """
        if not isinstance(artifact, dict):
            return False
        return all(isinstance(k, str) for k in artifact.keys())

    def _is_clear(self, artifact: Dict[str, Any]) -> bool:
        """
        Very simple clarity heuristic.
        """
        if not isinstance(artifact, dict):
            return False

        for value in artifact.values():
            if value is None:
                return False
        return True


class ABComparator(ABComparer):
    """
    Public alias for stable imports.
    """
    pass


def compare_variants(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """
    Lightweight comparison output without a decision.
    """
    return {
        "variant_a": a,
        "variant_b": b,
        "notes": "Comparison only; no autonomous decision.",
    }
