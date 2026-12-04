import json
import subprocess
import sys


def test_audit_review_queue_classifies_without_mutating(tmp_path):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    (source_root / "fa.txt").write_text("ترجمه با هوش مصنوعی", encoding="utf-8")
    review = tmp_path / "review.json"
    review.write_text(
        json.dumps({"reviews": [{"id": "x", "topic": "T", "source_file": "fa.txt", "category": "cross_language_source"}]})
        + "\n",
        encoding="utf-8",
    )
    output = tmp_path / "audit.json"
    subprocess.run(
        [sys.executable, "scripts/audit_review_queue.py", "--review-report", str(review), "--source-root", str(source_root), "--output", str(output)],
        check=True,
    )
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["total"] == 1
    assert result["counts"]["cross_language_source:persian_dominant"] == 1
    assert "no records" in result["policy"]
