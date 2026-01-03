from pathlib import Path

import json

from interfaces.llm_booster import _collect_rkc_artifacts, _heuristic_plan, run_booster


def test_heuristic_plan_detects_freshness():
    plan = _heuristic_plan("How do I install latest CUDA driver?")
    assert plan["needs_fresh_data"] is True
    assert plan["search_queries"]


def test_run_booster_without_llm(tmp_path):
    settings = {
        "booster_enable_memory": False,
        "booster_enable_project_files": False,
        "booster_enable_artifacts": False,
        "booster_enable_web": False,
    }
    result = run_booster(
        "Summarize the project.",
        llm=None,
        settings=settings,
        source_root=Path(tmp_path),
        memory_manager=None,
        language="en",
    )
    assert "boosted" in result
    assert "boosted_prompt" in result["boosted"]


def test_collect_rkc_artifacts(tmp_path):
    payload = {
        "type": "rkc_curation_report",
        "created_at": "2025-01-01T00:00:00Z",
        "source": "rkc",
        "content": {
            "summary": {"total": 1, "include": 1, "exclude": 0, "review": 0, "unreviewed": 0},
            "results": [
                {"unit_id": "u1", "decision": "include", "stored": True, "metadata": {"rkc": {}}}
            ],
        },
    }
    path = tmp_path / "rkc_curation_report_test.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    reports = _collect_rkc_artifacts(tmp_path, limit=1, result_limit=1)
    assert reports
    assert reports[0]["summary"]["total"] == 1
