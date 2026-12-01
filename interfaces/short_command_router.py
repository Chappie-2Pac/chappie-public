from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import shlex
from typing import Any, Dict, Optional

SCHEMA_PATH = Path(__file__).resolve().parent / "short_command_schema.json"


@dataclass(frozen=True)
class ShortCommandRequest:
    name: str
    args: Dict[str, Any]
    raw: str
    errors: tuple[str, ...] = ()
    unknown_options: tuple[str, ...] = ()


@dataclass(frozen=True)
class _ArgumentParseResult:
    args: Dict[str, Any]
    errors: tuple[str, ...] = ()
    unknown_options: tuple[str, ...] = ()


_MISSING = object()


def load_short_command_schema() -> Dict[str, Any]:
    if not SCHEMA_PATH.exists():
        return {}
    try:
        payload = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def parse_short_command(text: str) -> Optional[ShortCommandRequest]:
    normalized = (text or "").strip()
    if not normalized.startswith("/"):
        return None
    schema = load_short_command_schema()
    specs = schema.get("commands")
    if not isinstance(specs, list):
        return None
    try:
        parts = shlex.split(normalized)
    except ValueError:
        return None
    if not parts:
        return None
    command_token = parts[0][1:]
    if not command_token:
        return None
    spec = _find_command_spec(specs, command_token)
    if not spec:
        return None
    parsed = _parse_command_args(parts[1:], spec)
    return ShortCommandRequest(
        name=str(spec["name"]),
        args=parsed.args,
        raw=normalized,
        errors=parsed.errors,
        unknown_options=parsed.unknown_options,
    )


def _find_command_spec(specs: list[dict], name: str) -> Optional[dict]:
    lowered = name.strip().lower()
    for spec in specs:
        if not isinstance(spec, dict):
            continue
        spec_name = str(spec.get("name") or "").strip().lower()
        if spec_name == lowered:
            return spec
        aliases = spec.get("aliases") or []
        if isinstance(aliases, list):
            if lowered in [str(item).strip().lower() for item in aliases]:
                return spec
    return None


def _parse_command_args(tokens: list[str], spec: dict) -> _ArgumentParseResult:
    args: Dict[str, Any] = {}
    errors: list[str] = []
    unknown_options: list[str] = []
    option_specs = _option_specs(spec)
    positionals: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            positionals.extend(tokens[index + 1 :])
            break
        if token.startswith("--"):
            key, value, consumed, option_error, is_unknown = _parse_flag(
                tokens,
                index,
                option_specs,
            )
            index += consumed
            if is_unknown and key:
                unknown_options.append(key)
                if _rejects_unknown_options(spec):
                    errors.append(f"Unknown option --{key}.")
            if key:
                option = option_specs.get(key)
                if option_error:
                    errors.append(option_error)
                if value is not _MISSING and not (
                    is_unknown and _ignores_unknown_options(spec)
                ):
                    _merge_arg(
                        args,
                        key,
                        value,
                        repeatable=(
                            True if key in args else _is_repeatable(option)
                        )
                        if option is not None
                        else True,
                    )
            continue
        positionals.append(token)
        index += 1

    positional_specs = _positional_specs(spec, option_specs)
    position_index = 0
    for key, option in positional_specs:
        if _is_repeatable(option):
            while position_index < len(positionals):
                _merge_arg(args, key, positionals[position_index], repeatable=True)
                position_index += 1
            break
        if position_index >= len(positionals):
            break
        _merge_arg(
            args,
            key,
            positionals[position_index],
            repeatable=key in args,
        )
        position_index += 1

    while position_index < len(positionals):
        _merge_arg(args, "_extra", positionals[position_index], repeatable=True)
        position_index += 1
    return _ArgumentParseResult(
        args=args,
        errors=tuple(errors),
        unknown_options=tuple(unknown_options),
    )


def _parse_flag(
    tokens: list[str],
    index: int,
    option_specs: Optional[dict[str, dict[str, Any]]] = None,
) -> tuple[Optional[str], Any, int, Optional[str], bool]:
    token = tokens[index]
    raw = token[2:]
    if not raw:
        return None, _MISSING, 1, None, False

    negated = raw.startswith("no-") or raw.startswith("no_")
    option_name = raw[3:] if negated else raw
    if "=" in option_name:
        option_name, inline_value = option_name.split("=", 1)
        has_inline_value = True
    else:
        inline_value = None
        has_inline_value = False
    key = _normalize_key(option_name)
    option_specs = option_specs or {}
    option = option_specs.get(key)
    if option is None:
        if negated:
            return key, False, 1, None, True
        if has_inline_value:
            return key, _coerce_value(inline_value), 1, None, True
        if index + 1 < len(tokens) and not tokens[index + 1].startswith("--"):
            return key, _coerce_value(tokens[index + 1]), 2, None, True
        return key, True, 1, None, True

    option_type = _option_type(option)
    if negated:
        if option_type not in {"boolean", "bool"}:
            return (
                key,
                _MISSING,
                1,
                f"Option --{key} is not boolean and cannot be negated.",
                False,
            )
        return key, False, 1, None, False

    if has_inline_value:
        raw_value = inline_value
        consumed = 1
    elif option_type in {"boolean", "bool"}:
        if index + 1 < len(tokens) and _is_boolean_literal(tokens[index + 1]):
            raw_value = tokens[index + 1]
            consumed = 2
        else:
            raw_value = True
            consumed = 1
    elif index + 1 < len(tokens) and _can_consume_option_value(
        tokens[index + 1], option
    ):
        raw_value = tokens[index + 1]
        consumed = 2
    else:
        return (
            key,
            _MISSING,
            1,
            f"Option --{key} requires a value.",
            False,
        )

    value, error = _coerce_typed_value(raw_value, option, key)
    return key, value, consumed, error, False


def _option_specs(spec: dict) -> dict[str, dict[str, Any]]:
    raw_options = spec.get("options")
    if not isinstance(raw_options, dict):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for raw_key, raw_option in raw_options.items():
        key = _normalize_key(str(raw_key))
        if isinstance(raw_option, dict):
            result[key] = raw_option
        else:
            result[key] = {}
    return result


def _positional_specs(
    spec: dict,
    option_specs: dict[str, dict[str, Any]],
) -> list[tuple[str, dict[str, Any]]]:
    raw_positionals = spec.get("positional")
    if not isinstance(raw_positionals, list):
        return []
    result: list[tuple[str, dict[str, Any]]] = []
    for item in raw_positionals:
        if isinstance(item, dict):
            raw_name = item.get("name") or item.get("key")
            if not raw_name:
                continue
            key = _normalize_key(str(raw_name))
            option = dict(option_specs.get(key, {}))
            option.update(item)
        else:
            key = _normalize_key(str(item))
            option = option_specs.get(key, {})
        result.append((key, option))
    return result


def _option_type(option: dict[str, Any]) -> str:
    return str(option.get("type") or "string").strip().lower()


def _is_repeatable(option: Optional[dict[str, Any]]) -> bool:
    return bool(option and option.get("repeatable", False))


def _can_consume_option_value(token: str, option: dict[str, Any]) -> bool:
    if token == "--":
        return False
    # Repeatable string options are commonly used for pass-through arguments
    # (for example ``--arg --some-engine-flag``).  Other option-like values
    # still require the unambiguous ``--key=--value`` spelling.
    if token.startswith("--") and not (
        _is_repeatable(option) and _option_type(option) in {"string", "unknown", "any"}
    ):
        return False
    return True


def _is_boolean_literal(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if not isinstance(value, str):
        return False
    return value.strip().lower() in {
        "true",
        "false",
        "yes",
        "no",
        "on",
        "off",
        "1",
        "0",
        "y",
        "n",
        "ja",
        "nein",
    }


def _coerce_typed_value(
    value: Any,
    option: dict[str, Any],
    key: str,
) -> tuple[Any, Optional[str]]:
    option_type = _option_type(option)
    if option_type in {"boolean", "bool"}:
        if isinstance(value, bool):
            coerced = value
        elif _is_boolean_literal(value):
            coerced = str(value).strip().lower() in {"true", "yes", "on", "1", "y", "ja"}
        else:
            return value, f"Option --{key} expects a boolean value."
    elif option_type in {"number", "float", "double"}:
        try:
            coerced = float(value)
        except (TypeError, ValueError):
            return value, f"Option --{key} expects a number."
        if not math.isfinite(coerced):
            return value, f"Option --{key} expects a finite number."
    elif option_type in {"integer", "int"}:
        try:
            text = str(value).strip()
            coerced = int(text, 10)
        except (TypeError, ValueError):
            return value, f"Option --{key} expects an integer."
    elif option_type in {"list", "array"}:
        if isinstance(value, list):
            coerced = value
        else:
            coerced = [part.strip() for part in str(value).split(",") if part.strip()]
    elif option_type in {"unknown", "any", "object"}:
        coerced = value
    else:
        # Schema strings stay strings.  In particular, IDs such as ``1`` or
        # the text ``false`` must not be changed into booleans.
        coerced = str(value) if value is not None else value

    allowed = option.get("allowed")
    if isinstance(allowed, list) and allowed:
        if isinstance(coerced, str):
            allowed_match = next(
                (
                    item
                    for item in allowed
                    if str(item).strip().lower() == coerced.strip().lower()
                ),
                _MISSING,
            )
            if allowed_match is _MISSING:
                return coerced, f"Option --{key} must be one of: {', '.join(map(str, allowed))}."
            coerced = str(allowed_match)
        elif coerced not in allowed:
            return coerced, f"Option --{key} must be one of: {', '.join(map(str, allowed))}."
    return coerced, None


def _rejects_unknown_options(spec: dict) -> bool:
    value = spec.get("allow_unknown", spec.get("unknown_options", spec.get("unknown")))
    if isinstance(value, bool):
        return not value
    return str(value or "").strip().lower() in {"reject", "error", "disallow", "false"}


def _ignores_unknown_options(spec: dict) -> bool:
    value = spec.get("unknown_options", spec.get("unknown"))
    return str(value or "").strip().lower() in {"ignore", "ignored"}


def _normalize_key(value: str) -> str:
    return value.strip().lower().replace("-", "_")


def _coerce_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    lowered = value.strip().lower()
    if lowered in {"true", "yes", "on", "1"}:
        return True
    if lowered in {"false", "no", "off", "0"}:
        return False
    return value


def _merge_arg(
    args: Dict[str, Any],
    key: str,
    value: Any,
    *,
    repeatable: bool = True,
) -> None:
    if key not in args:
        args[key] = value
        return
    if not repeatable:
        args[key] = value
        return
    existing = args.get(key)
    if isinstance(existing, list):
        existing.append(value)
        return
    args[key] = [existing, value]
