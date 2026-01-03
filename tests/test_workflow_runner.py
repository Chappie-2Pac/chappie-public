import pytest

from scripts.run_chappie import _validate_workflow


def test_workflow_validation_accepts_valid_spec():
    workflow = {
        "id": "valid_workflow",
        "inputs": {"source": {"type": "repository", "path": "."}},
        "constraints": {
            "allow_suggestions": False,
            "allow_code_changes": False,
            "require_traceability": True,
        },
        "steps": [
            {"id": "step-1", "action": "analyze.structure", "output": "module_map"},
            {
                "id": "step-2",
                "action": "document.generate",
                "template": {"sections": ["Purpose", "Data Flow"]},
            },
        ],
        "outputs": {
            "artifacts": [
                {"type": "analysis_report", "name": "module_overview", "format": "markdown"}
            ]
        },
        "storage": {"save_to": "storage/artifacts/workflow_examples"},
    }

    _validate_workflow(workflow)


def test_workflow_validation_rejects_missing_output():
    workflow = {
        "id": "invalid_workflow",
        "inputs": {"source": {"type": "repository", "path": "."}},
        "constraints": {"allow_suggestions": False},
        "steps": [
            {"id": "step-1", "action": "analyze.structure"},
        ],
    }

    with pytest.raises(ValueError):
        _validate_workflow(workflow)


def test_workflow_validation_accepts_llm_generate():
    workflow = {
        "id": "llm_workflow",
        "inputs": {"source": {"type": "repository", "path": "."}},
        "constraints": {
            "allow_suggestions": True,
            "allow_code_changes": False,
            "allow_goal_inference": False,
        },
        "steps": [
            {
                "id": "step-1",
                "action": "llm.generate",
                "instruction": "Summarize the system.",
                "output": "llm_output",
            },
        ],
    }

    _validate_workflow(workflow)
