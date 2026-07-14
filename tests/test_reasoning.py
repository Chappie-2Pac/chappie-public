import pytest

from reasoning.planner import Plan
from reasoning.decomposition import decompose_task
from reasoning.verifier import verify_reasoning
from reasoning.ab_compare import compare_variants


def test_planner_creates_structure_not_goals():
    plan = Plan(steps=[
        "analyze input",
        "extract constraints",
        "generate options",
    ])

    assert isinstance(plan.steps, list)
    assert len(plan.steps) == 3

    # Planner must not inject goals or intent
    forbidden_terms = ["goal", "desire", "optimize", "self"]
    for step in plan.steps:
        for term in forbidden_terms:
            assert term not in step.lower()


def test_task_decomposition_is_purely_mechanical():
    task = "Design a memory module with STM and LTM"
    subtasks = decompose_task(task)

    assert isinstance(subtasks, list)
    assert len(subtasks) >= 2

    # No intent, no decisions, no conclusions
    forbidden_terms = ["should", "best", "decide", "i think"]
    for sub in subtasks:
        for term in forbidden_terms:
            assert term not in sub.lower()


def test_verifier_checks_consistency_only():
    reasoning_chain = [
        "STM stores recent context",
        "LTM stores persistent knowledge",
        "STM feeds into LTM",
    ]

    result = verify_reasoning(reasoning_chain)

    assert result.is_consistent is True
    assert hasattr(result, "issues")
    assert isinstance(result.issues, list)


def test_ab_compare_outputs_comparison_not_decision():
    a = {"latency_ms": 120, "memory_mb": 400}
    b = {"latency_ms": 90, "memory_mb": 550}

    comparison = compare_variants(a, b)

    assert "variant_a" in comparison
    assert "variant_b" in comparison

    # Must not contain a final decision
    forbidden_keys = ["winner", "choose", "decision"]
    for key in forbidden_keys:
        assert key not in comparison


def test_reasoning_is_repeatable_and_stateless():
    task = "Analyze artifact registry design"

    first = decompose_task(task)
    second = decompose_task(task)

    assert first == second
