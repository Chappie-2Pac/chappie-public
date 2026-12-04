import json
import subprocess
import sys


def test_build_review_packet_is_bounded_and_pending(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("Source context " * 100, encoding="utf-8")
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text(json.dumps({"id": "u1", "topic": "T", "text": "Unit text", "source_path": str(source), "source_file": source.name}) + "\n", encoding="utf-8")
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"reviews": [{"id": "u1", "category": "low_lexical_overlap", "recommendation": "review"}]}) + "\n", encoding="utf-8")
    output = tmp_path / "packet.json"
    subprocess.run([sys.executable, "scripts/build_review_packet.py", "--review-report", str(review), "--dataset", str(dataset), "--output", str(output), "--excerpt-chars", "20"], check=True)
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["packet_items"] == 1
    assert result["items"][0]["review_decision"] == "pending"
    assert len(result["items"][0]["source_excerpt"]) <= 20
