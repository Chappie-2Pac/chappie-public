import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import teaching_unit_extractor
from teaching_unit_extractor import valid_unit


def test_valid_unit_rejects_empty_required_model_fields():
    valid = {
        "type": "Concept",
        "topic": "A topic",
        "core_idea": "A useful idea.",
        "why_it_matters": "It supports learning.",
        "key_points": ["A concrete fact."],
    }
    assert valid_unit(valid)
    assert not valid_unit({**valid, "core_idea": ""})
    assert not valid_unit({**valid, "type": ""})
    assert not valid_unit({**valid, "topic": None})
    assert not valid_unit({**valid, "why_it_matters": None})
    assert not valid_unit({**valid, "key_points": []})
    assert not valid_unit({"type": "Concept", "core_idea": "A useful idea."})


def test_extractor_timeout_is_configurable(monkeypatch):
    seen = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "[]"}

    def fake_post(*args, **kwargs):
        seen.update(kwargs)
        return Response()

    monkeypatch.setattr(teaching_unit_extractor.requests, "post", fake_post)
    monkeypatch.setattr(teaching_unit_extractor, "OLLAMA_TIMEOUT_SECONDS", 7.5)

    teaching_unit_extractor.call_ollama("prompt")

    assert seen["timeout"] == 7.5


def test_extractor_parser_exposes_timeout():
    args = teaching_unit_extractor._parse_args(["--timeout", "3.5"])

    assert args.timeout == 3.5
