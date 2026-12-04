from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import scripts.llm_review_teaching_packet as review_script
from scripts.llm_review_teaching_packet import (
    REVIEW_DIMENSIONS,
    ReviewFormatError,
    ReviewDataError,
    _complete,
    _prompt,
    parse_model_review,
    review_packet,
)


def _response(decision: str = "accept", *, failed: str | None = None) -> str:
    dimensions = {
        name: ("fail" if name == failed else "pass")
        for name in REVIEW_DIMENSIONS
    }
    return json.dumps({
        "decision": decision,
        "dimensions": dimensions,
        "notes": "evidence checked",
    })


class _FakeLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[str] = []

    def generate(self, prompt: str, **kwargs: object) -> str:
        self.calls.append(prompt)
        return self.responses.pop(0)


class _TokenCountingLLM(_FakeLLM):
    class _Tokenizer:
        chat_template = None

        def __call__(self, prompt: str, **_: object) -> dict[str, list[int]]:
            return {"input_ids": list(range(len(prompt)))}

    _tokenizer = _Tokenizer()


def _packet(path: Path) -> list[dict[str, object]]:
    items = [
        {
            "id": "u1",
            "source_id": "s1",
            "source_sha256": "a" * 64,
            "source_file": "one.txt",
            "source_excerpt": "The complete first source contains",
            "unit_output": "- The complete first source contains",
            "source_truncated": True,
            "unit_truncated": True,
        },
        {
            "id": "u2",
            "source_id": "s2",
            "source_sha256": "b" * 64,
            "source_file": "two.txt",
            "source_excerpt": "The complete second source contains",
            "unit_output": "- The complete second source contains",
            "source_truncated": True,
            "unit_truncated": True,
        },
    ]
    path.write_text(
        json.dumps({"schema": "teaching-unit-review-v1", "items": items}) + "\n",
        encoding="utf-8",
    )
    return items


def _records(path: Path) -> None:
    rows = [
        {
            "unit_id": "u1",
            "source_sha256": "a" * 64,
            "instruction": "Extract key facts as exact-terminology bullet points.",
            "input": "The complete first source contains a concrete fact.",
            "output": "- The complete first source contains a concrete fact.",
            "output_truncated": False,
        },
        {
            "unit_id": "u2",
            "source_sha256": "b" * 64,
            "instruction": "Extract key facts as exact-terminology bullet points.",
            "input": "The complete second source contains a different fact.",
            "output": "- The complete second source contains a different fact.",
            "output_truncated": False,
        },
    ]
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def _bind_packet_to_records(packet: Path, records: Path) -> None:
    payload = json.loads(packet.read_text(encoding="utf-8"))
    payload["input_sha256"] = hashlib.sha256(records.read_bytes()).hexdigest()
    packet.write_text(json.dumps(payload) + "\n", encoding="utf-8")


def test_model_parser_is_strict_and_fail_closed() -> None:
    parsed = parse_model_review(_response())
    assert parsed["decision"] == "accept"
    assert set(parsed["dimensions"]) == set(REVIEW_DIMENSIONS)

    with pytest.raises(ReviewFormatError):
        parse_model_review(_response() + " trailing prose")
    with pytest.raises(ReviewFormatError):
        parse_model_review(_response("accept", failed="specificity"))
    unknown = json.loads(_response())
    unknown["dimensions"]["specificity"] = "unknown"
    with pytest.raises(ReviewFormatError):
        parse_model_review(json.dumps(unknown))

    assert _complete({"decision": "reject", "dimensions": {
        name: "pass" for name in REVIEW_DIMENSIONS
    }}) is False


def test_automated_prompt_binds_task_instruction_and_extractive_policy() -> None:
    prompt = _prompt(
        {"id": "u1", "source_file": "one.txt"},
        "The source contains a concrete fact.",
        "- The source contains a concrete fact.",
        "faithful",
        task_instruction=(
            "Extract key facts from the source excerpt as bullet points. "
            "Use exact terminology from the text."
        ),
    )

    assert "task_instruction" in prompt
    assert "Extract key facts from the source excerpt" in prompt
    assert "direct source wording with concrete facts is specific enough" in prompt


def test_automated_review_hydrates_full_records_and_resumes_checkpoint(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    output = tmp_path / "review.json"
    _packet(packet)
    _records(records)
    _bind_packet_to_records(packet, records)
    first = _FakeLLM([_response()])

    checkpoint = review_packet(
        packet,
        output,
        reviewer="automated-a",
        model_id="fake-model",
        profile="faithful",
        records_path=records,
        limit=1,
        retries=0,
        llm=first,
    )
    assert checkpoint["reviewed_items"] == 1
    assert checkpoint["pending_items"] == 1
    assert checkpoint["reviewer_kind"] == "automated_llm"
    assert checkpoint["evidence_mode"] == "full_jsonl_record"
    assert checkpoint["packet_sha256"] == hashlib.sha256(packet.read_bytes()).hexdigest()
    assert checkpoint["records_sha256"] == hashlib.sha256(records.read_bytes()).hexdigest()
    assert first.calls and "complete first source" in first.calls[0]
    assert "Extract key facts as exact-terminology bullet points" in first.calls[0]
    assert checkpoint["reviews"]["u1"]["evidence_truncated"] == {
        "source": False,
        "unit": False,
    }

    second = _FakeLLM([_response("reject", failed="specificity")])
    checkpoint = review_packet(
        packet,
        output,
        reviewer="automated-a",
        model_id="fake-model",
        profile="faithful",
        records_path=records,
        retries=0,
        llm=second,
    )
    assert checkpoint["reviewed_items"] == 2
    assert checkpoint["pending_items"] == 0
    assert checkpoint["failed_items"] == {}


def test_automated_review_keeps_uncertain_output_pending(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    output = tmp_path / "review.json"
    _packet(packet)
    _records(records)
    _bind_packet_to_records(packet, records)
    unknown = json.loads(_response())
    unknown["dimensions"]["completeness"] = "unknown"
    fake = _FakeLLM([json.dumps(unknown), json.dumps(unknown)])

    checkpoint = review_packet(
        packet,
        output,
        reviewer="automated-b",
        model_id="fake-model",
        records_path=records,
        retries=1,
        llm=fake,
    )
    assert checkpoint["reviewed_items"] == 0
    assert checkpoint["pending_items"] == 2
    assert set(checkpoint["failed_items"]) == {"u1", "u2"}
    assert len(fake.calls) == 4


def test_automated_review_rejects_overlong_prompts_before_generation(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    output = tmp_path / "review.json"
    _packet(packet)
    _records(records)
    _bind_packet_to_records(packet, records)
    fake = _TokenCountingLLM([])

    checkpoint = review_packet(
        packet,
        output,
        reviewer="automated-long",
        model_id="fake-model",
        profile="faithful",
        records_path=records,
        retries=0,
        max_input_tokens=5,
        llm=fake,
    )

    assert checkpoint["reviewed_items"] == 0
    assert checkpoint["pending_items"] == 2
    assert not fake.calls
    assert all("configured maximum" in error["reason"] for error in checkpoint["failed_items"].values())


def test_automated_review_requires_packet_input_hash_for_full_records(tmp_path: Path) -> None:
    packet = tmp_path / "packet.json"
    records = tmp_path / "records.jsonl"
    output = tmp_path / "review.json"
    _packet(packet)
    _records(records)

    with pytest.raises(ReviewDataError, match="input_sha256"):
        review_packet(
            packet,
            output,
            reviewer="automated-unbound",
            model_id="fake-model",
            records_path=records,
            retries=0,
            llm=_FakeLLM([]),
        )


def test_cli_reports_backend_load_failure_without_traceback(monkeypatch, capsys) -> None:
    def fail_backend(*_args, **_kwargs):
        raise RuntimeError("CUDA unknown error")

    monkeypatch.setattr(review_script, "review_packet", fail_backend)

    result = review_script.main(
        [
            "--input",
            "/tmp/packet.json",
            "--output",
            "/tmp/review.json",
            "--reviewer",
            "automated-test",
        ]
    )

    captured = capsys.readouterr()
    assert result == 2
    assert "llm_review_teaching_packet: CUDA unknown error" in captured.err
    assert "Traceback" not in captured.err
