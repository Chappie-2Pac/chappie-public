import json
import subprocess
import sys


def test_quality_gate_classifies_scripts_and_encoding_without_dropping(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        "\n".join(
            json.dumps(row, ensure_ascii=False)
            for row in [
                {"id": "foreign", "text": "Пример русского текста о данных.", "source_path": "a"},
                {"id": "mixed", "text": "English текст mixed scripts.", "source_path": "b"},
                {"id": "ocr", "text": "Useful text � with a replacement.", "source_path": "c"},
            ]
        )
        + "\n",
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
        ],
        check=True,
    )
    kept = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert len(kept) == 3
    assert next(row for row in kept if row["id"] == "foreign")["language_classification"] == "cyrillic"
    assert "review_source_noise" in next(row for row in kept if row["id"] == "mixed")["quality_flags"]
    assert "review_encoding" in next(row for row in kept if row["id"] == "ocr")["quality_flags"]
    assert summary["classified_language_counts"]["cyrillic"] == 1


def test_quality_gate_allows_technical_latin_terms_in_non_latin_text(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(
        json.dumps(
            {
                "id": "arabic-tech",
                "text": (
                    "تستخدم الشبكات العصبية التهيئة في PyTorch مع tanh و"
                    " xavier_uniform_ لتحسين الأوزان."
                ),
                "source_path": "lesson.txt",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )
    row = json.loads(output.read_text(encoding="utf-8"))
    assert "review_source_noise" not in row["quality_flags"]


def test_quality_gate_routes_bom_as_encoding_review(tmp_path):
    source = tmp_path / "input.jsonl"
    output = tmp_path / "output.jsonl"
    report = tmp_path / "report.json"
    source.write_text(json.dumps({"id": "bom", "text": "\ufeffUseful source text."}) + "\n", encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--input", str(source),
            "--output", str(output),
            "--report", str(report),
            "--min-chars", "1",
        ],
        check=True,
    )
    row = json.loads(output.read_text(encoding="utf-8"))
    assert "review_encoding" in row["quality_flags"]
