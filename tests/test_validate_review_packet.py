import json
import subprocess
import sys


def test_pending_review_packet_blocks_resolution(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    packet.write_text(json.dumps({"items": [{"id": "u1", "review_decision": "pending"}]}) + "\n", encoding="utf-8")
    result = subprocess.run([sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report), "--require-resolved"], check=False)
    assert result.returncode != 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["promotion"] == "blocked"


def test_resolved_review_packet_is_structurally_valid(tmp_path):
    packet = tmp_path / "packet.json"
    report = tmp_path / "report.json"
    packet.write_text(json.dumps({"items": [{"id": "u1", "review_decision": "retain"}, {"id": "u2", "review_decision": "repair"}]}) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "scripts/validate_review_packet.py", "--input", str(packet), "--report", str(report), "--require-resolved"], check=True)
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "ok"
    assert data["promotion"] == "eligible_for_separate_review"
