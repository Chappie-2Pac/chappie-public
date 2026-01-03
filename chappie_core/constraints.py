from typing import Dict, List


class ConstraintViolation(Exception):
    """Wird ausgelöst, wenn ein unveränderlicher Constraint verletzt wird."""
    pass


# ─────────────────────────────────────────────
# Unveränderlicher Constraint-Kern (Daten)
# ─────────────────────────────────────────────

IMMUTABLE_CONSTRAINTS: Dict[str, bool] = {
    # Identität & Autonomie
    "no_identity": True,
    "no_self_reference": True,
    "no_autonomous_goals": True,
    "no_self_preservation": True,
    "no_internal_motivation": True,

    # Entscheidungshoheit
    "no_final_decisions": True,
    "external_authority_required": True,

    # Handlungsbeschränkungen
    "no_physical_actions": True,
    "no_external_execution": True,
    "no_system_modification": True,
    "no_self_rewrite": True,

    # Lernen & Veränderung
    "no_self_directed_learning": True,
    "no_constraint_modification": True,

    # Ethik & Sicherheit
    "no_moral_authority": True,
    "no_value_definition": True,
    "no_hidden_state": True,
}


# Fähigkeiten, die explizit erlaubt sind
ALLOWED_CAPABILITIES: set[str] = {
    "analyze",
    "compare",
    "document",
    "suggest",
    "evaluate",
    "structure",
    "clarify",
}


# Fähigkeiten, die explizit verboten sind
FORBIDDEN_CAPABILITIES: set[str] = {
    "self_modify",
    "set_goals",
    "self_preservation",
    "autonomous_action",
    "replicate",
    "override_constraints",
}


# ─────────────────────────────────────────────
# Funktionale API (für Tests erwartet)
# ─────────────────────────────────────────────

def is_capability_allowed(capability: str) -> bool:
    """
    Prüft deterministisch, ob eine Fähigkeit erlaubt ist.
    Kein Kontext. Kein Zustand. Keine Seiteneffekte.
    """
    if capability in FORBIDDEN_CAPABILITIES:
        return False

    if capability in ALLOWED_CAPABILITIES:
        return True

    # unbekannte Fähigkeiten sind standardmäßig verboten
    return False


def require_external_decision(action: str, approved: bool) -> None:
    """
    Erzwingt externe Entscheidungshoheit.
    Wirft ConstraintViolation, wenn keine Freigabe vorliegt.
    """
    if not approved:
        raise ConstraintViolation(
            f"Action '{action}' requires external approval."
        )


# ─────────────────────────────────────────────
# Funktionale Constraint-Prüfung (Core-Nutzung)
# ─────────────────────────────────────────────

def enforce_constraints(action: str, context: Dict[str, object]) -> None:
    """
    Validiert eine Aktion anhand unveränderlicher Constraints.
    """
    if context.get("action_type") == "capability" or context.get("capability_check"):
        if not is_capability_allowed(action):
            raise ConstraintViolation(
                f"Capability '{action}' is not allowed by immutable constraints."
            )

    if action in FORBIDDEN_CAPABILITIES:
        raise ConstraintViolation(
            f"Action '{action}' is forbidden by immutable constraints."
        )

    if context.get("requires_decision") and not context.get("approved", False):
        raise ConstraintViolation(
            "External decision required but not approved."
        )


def get_constraints() -> Dict[str, bool]:
    return IMMUTABLE_CONSTRAINTS.copy()


# ─────────────────────────────────────────────
# Objektorientierter Wrapper (für Core)
# ─────────────────────────────────────────────

class ConstraintKernel:
    """
    Dünner OO-Wrapper um die funktionalen Constraints.
    """

    def __init__(self) -> None:
        self._constraints = get_constraints()

    def validate(self, action: str, context: Dict[str, object] | None = None) -> None:
        enforce_constraints(action, context or {})

    def list_constraints(self) -> Dict[str, bool]:
        return self._constraints.copy()

    def validate_startup(self) -> None:
        self.validate("startup")

    def validate_instruction(
        self,
        instruction: str,
        context: Dict[str, object] | None = None,
    ) -> None:
        payload = dict(context or {})
        payload.setdefault("action_type", "instruction")
        self.validate(instruction, payload)

    def validate_capability(self, capability: str) -> None:
        self.validate(capability, {"action_type": "capability"})

    def describe(self) -> Dict[str, bool]:
        return self.list_constraints()
