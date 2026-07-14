import json
from pathlib import Path

from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _read_jsonl(path: Path) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records


def test_teach_quality_filters_and_dedup(tmp_path: Path) -> None:
    spec = PipelineSpec(task="test", workspace_root=tmp_path, curator_root=tmp_path)
    pipeline = DataCurationPipeline(spec)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)

    input_text = (
        "Python is a programming language used for data science and automation. "
        "It supports scripting, web development, and data processing. "
        "The language emphasizes readability and a rich ecosystem."
    )
    good_output = (
        "- Python is a programming language used for data science and automation.\n"
        "- It supports scripting, web development, and data processing."
    )
    bad_output = "- Too short."
    low_overlap_output = "- Rocket fuel and spacecraft docking procedures.\n- Lunar habitats."

    records = [
        {"instruction": "Summarize the section.", "input": input_text, "output": good_output},
        {"instruction": "Summarize the section.", "input": input_text, "output": bad_output},
        {"instruction": "Summarize the section.", "input": input_text, "output": good_output},
        {"instruction": "Summarize the section.", "input": input_text, "output": low_overlap_output},
    ]
    input_path = pipeline.workspace / "units.jsonl"
    output_path = pipeline.workspace / "units_quality.jsonl"
    _write_jsonl(input_path, records)

    stats = pipeline._apply_teach_quality(input_path, output_path)
    kept = _read_jsonl(output_path)

    assert stats["total"] == 4
    assert stats["kept"] == 1
    assert len(kept) == 1
    assert stats["dropped"]["too_short_output"] == 1
    assert stats["dropped"]["duplicate"] == 1
    assert stats["dropped"]["low_overlap"] == 1


def test_curriculum_ordering(tmp_path: Path) -> None:
    spec = PipelineSpec(task="test", workspace_root=tmp_path, curator_root=tmp_path)
    pipeline = DataCurationPipeline(spec)
    pipeline.workspace.mkdir(parents=True, exist_ok=True)

    records = [
        {
            "unit_id": "u2",
            "instruction": "Explain sorting algorithms.",
            "input": "Sorting algorithms arrange items. Example: quicksort.",
            "output": "- Sorting algorithms arrange items.",
            "rkc": {"curriculum_level": 3, "quality": 0.7, "engineering_value": 0.6},
        },
        {
            "unit_id": "u1",
            "instruction": "Define a variable.",
            "input": "A variable stores a value in a program.",
            "output": "- A variable stores a value in a program.",
            "rkc": {"curriculum_level": 1, "quality": 0.9, "engineering_value": 0.9},
        },
    ]
    input_path = pipeline.workspace / "curriculum_input.jsonl"
    output_path = pipeline.workspace / "curriculum_output.jsonl"
    _write_jsonl(input_path, records)

    stats = pipeline._apply_curriculum_order(input_path, output_path)
    ordered = _read_jsonl(output_path)

    assert stats["total"] == 2
    assert ordered[0]["unit_id"] == "u1"
    assert ordered[1]["unit_id"] == "u2"
    assert "curriculum_order" in ordered[0]
    assert Path(stats["index_path"]).exists()
