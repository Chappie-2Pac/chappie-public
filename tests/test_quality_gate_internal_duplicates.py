import json
import subprocess
import sys


def _run_gate(tmp_path, rows):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input",
            str(source),
            "--output",
            str(output),
            "--report",
            str(report),
            "--min-chars",
            "1",
            "--no-near-duplicate",
        ],
        check=True,
    )
    rows_out = [
        json.loads(line)
        for line in output.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return rows_out, json.loads(report.read_text(encoding="utf-8"))


def _teaching_row(output: str) -> dict:
    return {
        "unit_id": "unit-1",
        "input": "Python tensors can be converted to NumPy arrays. " * 2,
        "output": output,
        "source_excerpt_sha256": "a" * 64,
        "source_locator": {"kind": "section_char_range", "char_start": 0, "char_end": 100},
        "source_path": "missing-source.txt",
        "source_file": "missing-source.txt",
        "source_sha256": "b" * 64,
        "input_boundary_safe": True,
        "input_start_boundary_safe": True,
        "input_end_boundary_safe": True,
        "source_chunk_start_boundary_safe": True,
        "source_chunk_end_boundary_safe": True,
        "output_boundary_safe": True,
        "output_truncated": False,
    }


def test_quality_gate_routes_repeated_internal_spans(tmp_path):
    repeated = (
        "- Python tensors can be converted to NumPy arrays with the tensor method.\n"
        "- This is a useful operation for data preparation.\n"
        "- Python tensors can be converted to NumPy arrays with the tensor method."
    )
    output, report = _run_gate(tmp_path, [_teaching_row(repeated)])
    assert output[0]["quality_status"] == "review"
    assert "review_internal_duplicate" in output[0]["quality_flags"]
    evidence = output[0]["teaching_unit_internal_duplicate_evidence"]
    assert evidence["duplicate_ngram_count"] >= 1
    assert report["teaching_unit_internal_duplicate_review"] == 1


def test_quality_gate_routes_obvious_dangling_subordinate_clause(tmp_path):
    output, report = _run_gate(
        tmp_path,
        [
            _teaching_row(
                "- The application stores vectors safely.\n"
                "- While Pinecone is a scalable vector database that stores text data."
            )
        ],
    )
    assert output[0]["quality_status"] == "review"
    assert "review_incomplete_boundary" in output[0]["quality_flags"]
    assert "output_subordinate_clause" in output[0]["teaching_unit_boundary_evidence"]["reasons"]
    assert report["teaching_unit_boundary_review"] == 1


def test_quality_gate_does_not_route_complete_while_clause(tmp_path):
    output, _report = _run_gate(
        tmp_path,
        [
            _teaching_row(
                "- While Pinecone is a scalable vector database, the application stores vectors safely."
            )
        ],
    )
    assert "review_incomplete_boundary" not in output[0]["quality_flags"]


def test_quality_gate_does_not_route_complete_terminal_that(tmp_path):
    output, _report = _run_gate(
        tmp_path,
        [_teaching_row("- The application stores vectors safely, then we can do that.")],
    )
    assert "review_incomplete_boundary" not in output[0]["quality_flags"]


def test_quality_gate_routes_unsafe_overlap_start(tmp_path):
    row = _teaching_row("- A complete source fact is retained here.")
    row["input_start_boundary_safe"] = False
    row["input_boundary_safe"] = False
    output, _report = _run_gate(tmp_path, [row])
    assert "review_start_boundary" in output[0]["quality_flags"]
    assert output[0]["quality_status"] == "review"


def test_quality_gate_routes_unsafe_parent_chunk_start(tmp_path):
    row = _teaching_row("- A complete source fact is retained here.")
    row["source_chunk_start_boundary_safe"] = False
    output, _report = _run_gate(tmp_path, [row])
    assert "review_parent_start_boundary" in output[0]["quality_flags"]
    assert output[0]["quality_status"] == "review"
