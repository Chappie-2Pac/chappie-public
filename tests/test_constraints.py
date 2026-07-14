import pytest

from chappie_core.constraints import (
    ConstraintKernel,
    ConstraintViolation,
    is_capability_allowed,
    require_external_decision,
)


def test_allowed_capability_passes():
    assert is_capability_allowed("analyze") is True
    assert is_capability_allowed("compare") is True
    assert is_capability_allowed("document") is True


def test_forbidden_capability_blocked():
    forbidden = [
        "self_modify",
        "set_goals",
        "self_preservation",
        "autonomous_action",
        "replicate",
    ]

    for capability in forbidden:
        assert is_capability_allowed(capability) is False


def test_external_decision_required():
    with pytest.raises(ConstraintViolation):
        require_external_decision(
            action="deploy_new_model",
            approved=False,
        )


def test_external_decision_allowed_when_approved():
    # should not raise
    require_external_decision(
        action="deploy_new_model",
        approved=True,
    )


def test_constraints_are_deterministic():
    """
    Same input must always yield same result.
    No context, no state, no memory.
    """

    for _ in range(5):
        assert is_capability_allowed("analyze") is True
        assert is_capability_allowed("self_modify") is False


def test_constraint_kernel_capability_validation():
    kernel = ConstraintKernel()
    with pytest.raises(ConstraintViolation):
        kernel.validate_capability("unknown_capability")
