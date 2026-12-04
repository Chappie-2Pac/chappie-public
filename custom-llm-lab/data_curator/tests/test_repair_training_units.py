import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from repair_training_units import process, repair_record, split_readable


def test_split_readable_preserves_all_text():
    text = "Absatz eins mit Inhalt.\n\nAbsatz zwei mit weiterem Inhalt. " * 30
    parts = split_readable(text, 256)
    assert len(parts) > 1
    assert "".join(parts) == text
    assert all(len(part) <= 256 for part in parts)


def test_split_readable_preserves_unicode_and_whitespace_exactly():
    text = ("  NBSP\u00a0emoji 🙂\tline\n\n" * 80) + "  end  "
    parts = split_readable(text, 256)
    assert "".join(parts) == text
    assert all(len(part) <= 256 for part in parts)


def test_process_segments_without_overwriting_input(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "repaired.jsonl"
    report = tmp_path / "report.json"
    text = "A useful technical sentence. " * 150
    source.write_text(json.dumps({"id": "u-1", "text": text}) + "\n", encoding="utf-8")
    result = process(source, output, report, 256)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert result["counts"]["segmented_without_loss"] == 1
    assert len(rows) > 1
    assert source.read_text(encoding="utf-8").count("u-1") == 1
    assert all(row["segment_of"] == "u-1" for row in rows)
    assert "".join(row["text"] for row in rows) == text
    assert [row["segment_index"] for row in rows] == list(range(1, len(rows) + 1))
    assert all(row["segment_count"] == len(rows) for row in rows)
    assert all(row["repair_status"] == "segmented_without_loss" for row in rows)


def test_trailing_cut_marker_is_reviewed_not_deleted(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "repaired.jsonl"
    report = tmp_path / "report.json"
    original = {"id": "u-2", "text": "Potentially useful content…"}
    source.write_text(json.dumps(original) + "\n", encoding="utf-8")
    result = process(source, output, report, 256)
    assert result["counts"]["review_trailing_cut_marker"] == 1
    assert json.loads(output.read_text(encoding="utf-8")) == original


def test_records_without_ids_get_unique_segment_ids(tmp_path):
    source = tmp_path / "units.jsonl"
    output = tmp_path / "repaired.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps({"text": "alpha " * 500})
        + "\n"
        + json.dumps({"text": "beta " * 500})
        + "\n",
        encoding="utf-8",
    )

    process(source, output, report, max_chars=256)

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    ids = [record["id"] for record in records]
    assert len(ids) == len(set(ids))
    assert any(record["segment_of"] == "line-1" for record in records)
    assert any(record["segment_of"] == "line-2" for record in records)


def test_split_avoids_tiny_final_remainder(tmp_path):
    source = tmp_path / "units.jsonl"
    output = tmp_path / "repaired.jsonl"
    report = tmp_path / "report.json"
    source.write_text(json.dumps({"id": "u-3", "text": "word " * 411}) + "\n", encoding="utf-8")

    process(source, output, report, max_chars=2048)

    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 2
    assert min(len(record["text"]) for record in records) >= 200
    assert "".join(record["text"] for record in records) == "word " * 411


def test_split_guarantees_final_segment_at_minimum_limit():
    text = "x" * 450
    parts = split_readable(text, 256)
    assert [len(part) for part in parts] == [250, 200]
    assert "".join(parts) == text


@pytest.mark.parametrize(
    ("record", "status"),
    [
        ({"text": None}, "invalid_text"),
        ({"text": " \t\n"}, "empty_text"),
        ({"id": "u-short", "text": "short"}, "unchanged"),
        ({"id": "u-marker", "text": "tail [TRUNCATED]  "}, "review_trailing_cut_marker"),
    ],
)
def test_repair_record_statuses_are_directly_observable(record, status):
    repaired, actual = repair_record(record, 256)
    assert actual == status
    if status in {"invalid_text", "empty_text"}:
        assert repaired == []
    else:
        assert repaired == [record]


@pytest.mark.parametrize("marker", ["...", "…", "[cut]", "[truncated]", "[abgeschnitten]"])
def test_all_trailing_cut_markers_are_reviewed(marker):
    repaired, status = repair_record({"id": "marker", "text": f"tail {marker}  "}, 256)
    assert status == "review_trailing_cut_marker"
    assert repaired == [{"id": "marker", "text": f"tail {marker}  "}]


@pytest.mark.parametrize("max_chars", [0, -1, 255, True, "256"])
def test_public_functions_reject_invalid_max_chars(max_chars):
    with pytest.raises(ValueError):
        split_readable("text", max_chars)
    with pytest.raises(ValueError):
        repair_record({"text": "text"}, max_chars)


def test_process_report_covers_all_statuses_and_exact_output(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "repaired.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        "\n".join(
            [
                json.dumps({"id": "unchanged", "text": "short"}),
                json.dumps({"id": "long", "text": "x" * 600}),
                json.dumps({"id": "marker", "text": "tail [TRUNCATED]  "}),
                json.dumps({"id": "empty", "text": " \t"}),
                json.dumps({"id": "invalid", "text": None}),
                "not-json",
                "[]",
                "",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    result = process(source, output, report, 256)
    report_data = json.loads(report.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]

    assert result == report_data
    assert report_data["schema"] == 1
    assert report_data["max_chars"] == 256
    assert report_data["input"] == str(source)
    assert report_data["output"] == str(output)
    assert report_data["counts"] == {
        "input": 7,
        "output": 5,
        "unchanged": 1,
        "segmented_without_loss": 1,
        "review_trailing_cut_marker": 1,
        "empty_text": 1,
        "invalid_text": 3,
    }
    assert len(rows) == 5
    assert "".join(row["text"] for row in rows if row.get("segment_of") == "long") == "x" * 600
    assert rows[-1] == {"id": "marker", "text": "tail [TRUNCATED]  "}


@pytest.mark.parametrize("alias_kind", ["same", "symlink", "hardlink"])
def test_process_rejects_input_aliases_without_touching_source(tmp_path, alias_kind):
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps({"id": "u", "text": "safe"}) + "\n", encoding="utf-8")
    original = source.read_bytes()
    if alias_kind == "same":
        output = source
    elif alias_kind == "symlink":
        output = tmp_path / "output.jsonl"
        output.symlink_to(source)
    else:
        output = tmp_path / "output.jsonl"
        os.link(source, output)

    with pytest.raises(ValueError, match="paths must be distinct"):
        process(source, output, tmp_path / "report.json", 256)
    assert source.read_bytes() == original


def test_process_rejects_report_alias_and_output_report_collision(tmp_path):
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps({"id": "u", "text": "safe"}) + "\n", encoding="utf-8")
    report_alias = tmp_path / "report.json"
    os.link(source, report_alias)
    with pytest.raises(ValueError, match="paths must be distinct"):
        process(source, tmp_path / "output.jsonl", report_alias, 256)

    output = tmp_path / "same.jsonl"
    with pytest.raises(ValueError, match="paths must be distinct"):
        process(source, output, output, 256)


@pytest.mark.parametrize("pair", ["input_report_symlink", "input_report_hardlink", "output_report_symlink", "output_report_hardlink"])
def test_process_rejects_all_remaining_alias_pairs(tmp_path, pair):
    source = tmp_path / "input.jsonl"
    source.write_text(json.dumps({"id": "u", "text": "safe"}) + "\n", encoding="utf-8")
    original_source = source.read_bytes()
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"

    if pair == "input_report_symlink":
        report.symlink_to(source)
    elif pair == "input_report_hardlink":
        os.link(source, report)
    elif pair == "output_report_symlink":
        output.write_bytes(b"existing-output")
        report.symlink_to(output)
    else:
        output.write_bytes(b"existing-output")
        os.link(output, report)
    if pair.startswith("input_report"):
        output.write_bytes(b"existing-output")
    original_output = output.read_bytes() if output.exists() else None
    original_report = report.read_bytes() if report.exists() and not report.is_symlink() else None

    with pytest.raises(ValueError, match="paths must be distinct"):
        process(source, output, report, 256)
    assert source.read_bytes() == original_source
    if original_output is not None:
        assert output.read_bytes() == original_output
    if original_report is not None:
        assert report.read_bytes() == original_report


def test_process_rejects_exact_input_report_alias_without_touching_output(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    source.write_text(json.dumps({"id": "u", "text": "safe"}) + "\n", encoding="utf-8")
    output.write_bytes(b"existing-output")
    original_source = source.read_bytes()
    original_output = output.read_bytes()

    with pytest.raises(ValueError, match="paths must be distinct"):
        process(source, output, source, 256)
    assert source.read_bytes() == original_source
    assert output.read_bytes() == original_output


def test_process_uses_stable_line_ids_for_non_string_or_empty_ids(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        "\n".join(
            [
                json.dumps({"id": 0, "text": "zero"}),
                json.dumps({"id": False, "text": "false"}),
                json.dumps({"id": "", "text": "empty"}),
                json.dumps({"id": "   ", "text": "spaces"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    process(source, output, report, 256)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in rows] == ["line-1", "line-2", "line-3", "line-4"]


def test_process_rejects_duplicate_record_ids_before_writing(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps({"id": "duplicate", "text": "one"})
        + "\n"
        + json.dumps({"id": "duplicate", "text": "two"})
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate record id"):
        process(source, output, report, 256)
    assert not output.exists()
    assert not report.exists()


def test_process_validation_does_not_touch_existing_outputs(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(json.dumps({"id": "u", "text": "safe"}) + "\n", encoding="utf-8")
    output.write_bytes(b"old-output")
    report.write_bytes(b"old-report")

    with pytest.raises(ValueError):
        process(source, output, report, 255)
    assert output.read_bytes() == b"old-output"
    assert report.read_bytes() == b"old-report"

    source.write_text(
        json.dumps({"id": "duplicate", "text": "one"})
        + "\n"
        + json.dumps({"id": "duplicate", "text": "two"})
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate record id"):
        process(source, output, report, 256)
    assert output.read_bytes() == b"old-output"
    assert report.read_bytes() == b"old-report"


def test_process_rejects_invalid_max_chars_before_reading_empty_input(tmp_path):
    source = tmp_path / "empty.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_bytes(b"")
    output.write_bytes(b"old-output")
    report.write_bytes(b"old-report")

    with pytest.raises(ValueError, match="at least 256"):
        process(source, output, report, 255)
    assert source.read_bytes() == b""
    assert output.read_bytes() == b"old-output"
    assert report.read_bytes() == b"old-report"


def test_process_rejects_generated_segment_id_collision_before_writing(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps({"id": "base", "text": "x" * 600})
        + "\n"
        + json.dumps({"id": "base::segment-001", "text": "short"})
        + "\n",
        encoding="utf-8",
    )
    output.write_bytes(b"old-output")
    report.write_bytes(b"old-report")

    with pytest.raises(ValueError, match="duplicate output id"):
        process(source, output, report, 256)
    assert output.read_bytes() == b"old-output"
    assert report.read_bytes() == b"old-report"
