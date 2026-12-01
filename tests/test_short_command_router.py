from __future__ import annotations

from interfaces.short_command_router import parse_short_command


def test_repeatable_positionals_and_options_are_preserved() -> None:
    request = parse_short_command(
        "/scan /data/one /data/two --lang de,en --lang en --include-unknown"
    )

    assert request is not None
    assert request.errors == ()
    assert request.args["source"] == ["/data/one", "/data/two"]
    assert request.args["lang"] == ["de,en", "en"]
    assert request.args["include_unknown"] is True


def test_typed_values_do_not_use_legacy_boolean_coercion() -> None:
    request = parse_short_command(
        "/transcribe /data --audit false --audit-threshold 0.9 --run-id 1"
    )

    assert request is not None
    assert request.errors == ()
    assert request.args["audit"] is False
    assert request.args["audit_threshold"] == 0.9
    assert request.args["run_id"] == "1"


def test_boolean_option_does_not_consume_following_positional() -> None:
    request = parse_short_command("/scan --include-unknown /one /two")

    assert request is not None
    assert request.errors == ()
    assert request.args["include_unknown"] is True
    assert request.args["source"] == ["/one", "/two"]


def test_repeatable_string_option_accepts_option_like_values() -> None:
    request = parse_short_command("/train /data --arg --foo --arg=--bar")

    assert request is not None
    assert request.errors == ()
    assert request.args["arg"] == ["--foo", "--bar"]


def test_unknown_options_are_reported_but_remain_backward_compatible() -> None:
    request = parse_short_command("/scan /data --future-value yes")

    assert request is not None
    assert request.errors == ()
    assert request.unknown_options == ("future_value",)
    assert request.args["future_value"] is True


def test_invalid_typed_or_allowed_options_are_reported() -> None:
    request = parse_short_command(
        "/transcribe /data --audit-threshold not-a-number --preset unknown"
    )

    assert request is not None
    assert any("expects a number" in error for error in request.errors)
    assert any("must be one of" in error for error in request.errors)


def test_missing_value_and_boolean_negation_are_handled() -> None:
    missing = parse_short_command("/scan /data --lang")
    negated = parse_short_command("/scan /data --no-include-unknown")

    assert missing is not None
    assert any("requires a value" in error for error in missing.errors)
    assert negated is not None
    assert negated.errors == ()
    assert negated.args["include_unknown"] is False
