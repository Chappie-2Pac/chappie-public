from typing import List, Dict, Any, Tuple


class VerificationResult:
    def __init__(
        self,
        valid: bool,
        warnings: List[str] | None = None,
        errors: List[str] | None = None,
    ):
        self.valid = valid
        self.warnings = warnings or []
        self.errors = errors or []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "warnings": self.warnings,
            "errors": self.errors,
        }

    @property
    def is_consistent(self) -> bool:
        return self.valid and not self.errors

    @property
    def issues(self) -> List[str]:
        return self.errors + self.warnings


class ReasoningVerifier:
    """
    Verifies reasoning steps for structural validity,
    capability compliance and basic consistency.
    """

    def __init__(self, allowed_capabilities: List[str]):
        self.allowed_capabilities = set(allowed_capabilities)

    def verify(self, steps: List[Dict[str, Any]]) -> VerificationResult:
        warnings: List[str] = []
        errors: List[str] = []

        if not steps:
            errors.append("No reasoning steps provided.")
            return VerificationResult(valid=False, warnings=warnings, errors=errors)

        seen: set[Tuple[str, str]] = set()

        for idx, step in enumerate(steps):
            prefix = f"Step {idx + 1}:"

            action = step.get("action")
            description = step.get("description")

            if not action:
                errors.append(f"{prefix} Missing 'action'.")
                continue

            if action not in self.allowed_capabilities:
                errors.append(f"{prefix} Action '{action}' is not allowed.")
                continue

            if not description or not description.strip():
                errors.append(f"{prefix} Empty or missing description.")
                continue

            key = (action, description.strip())
            if key in seen:
                warnings.append(f"{prefix} Duplicate reasoning step detected.")
            else:
                seen.add(key)

        return VerificationResult(
            valid=len(errors) == 0,
            warnings=warnings,
            errors=errors,
        )


# ─────────────────────────────────────────────
# Öffentliche API (erwartet von __init__.py & Tests)
# ─────────────────────────────────────────────

class Verifier(ReasoningVerifier):
    """
    Öffentlicher Verifier-Alias für stabile Imports.
    """
    pass


def verify_reasoning(reasoning_chain: List[str]) -> VerificationResult:
    """
    Minimal consistency check for a reasoning chain.
    """
    if not reasoning_chain:
        return VerificationResult(valid=False, errors=["Empty reasoning chain."])

    return VerificationResult(valid=True)
