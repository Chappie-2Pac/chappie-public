from __future__ import annotations

from scripts.evaluate_review_agreement import evaluate


def _review(decision: str = "accept", *, failed: str | None = None) -> dict:
    dimensions = {
        name: ("fail" if name == failed else "pass")
        for name in (
            "source_faithfulness",
            "specificity",
            "completeness",
            "no_invented_claims",
            "duplicate_free",
        )
    }
    return {"decision": decision, "dimensions": dimensions}


def test_two_complete_reviewers_pass_with_perfect_agreement() -> None:
    left = {f"u{i}": _review() for i in range(4)}
    right = {f"u{i}": _review() for i in range(4)}

    report = evaluate(left, right, min_items=4, min_kappa=0.8)

    assert report["status"] == "pass"
    assert report["promotion"] == "eligible_for_separate_review"
    assert report["metrics"]["decision_cohen_kappa"] == 1.0
    assert report["metrics"]["unresolved_disagreements"] == 0


def test_disagreement_requires_adjudication_and_does_not_fake_a_pass() -> None:
    left = {f"u{i}": _review() for i in range(4)}
    right = {f"u{i}": _review() for i in range(4)}
    right["u3"] = _review("reject", failed="specificity")

    pending = evaluate(left, right, min_items=4, min_kappa=0.0)
    assert pending["status"] == "review_pending"
    assert pending["metrics"]["unresolved_disagreements"] == 1

    resolved = evaluate(
        left,
        right,
        adjudication={"u3": _review("reject", failed="specificity")},
        min_items=4,
        min_kappa=0.0,
    )
    assert resolved["status"] == "pass"
    assert resolved["metrics"]["adjudicated_disagreements"] == 1


def test_missing_reviewer_and_dimensions_remain_blocked() -> None:
    left = {"u1": _review()}
    right = {"u2": {"decision": "accept", "dimensions": {}}}

    report = evaluate(left, right, min_items=1, min_kappa=0.0)

    assert report["status"] == "review_pending"
    assert report["promotion"] == "blocked"
    assert report["missing_ids"]["from_a"] == ["u2"]
    assert report["metrics"]["comparable_items"] == 0
