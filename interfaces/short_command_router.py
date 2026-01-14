from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shlex
from typing import Any, Dict, Optional

SCHEMA_PATH = Path(__file__).resolve().parent / "short_command_schema.json"


@dataclass(frozen=True)
class ShortCommandRequest:
    name: str
    args: Dict[str, Any]
    raw: str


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
    args = _parse_command_args(parts[1:], spec)
    return ShortCommandRequest(name=spec["name"], args=args, raw=normalized)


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


def _parse_command_args(tokens: list[str], spec: dict) -> Dict[str, Any]:
    args: Dict[str, Any] = {}
    positionals: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("--"):
            key, value, consumed = _parse_flag(tokens, index)
            index += consumed
            if key:
                _merge_arg(args, key, value)
            continue
        positionals.append(token)
        index += 1

    positional_keys = spec.get("positional") if isinstance(spec.get("positional"), list) else []
    for idx, value in enumerate(positionals):
        if idx < len(positional_keys):
            key = _normalize_key(str(positional_keys[idx]))
            _merge_arg(args, key, value)
        else:
            _merge_arg(args, "_extra", value)
    return args


def _parse_flag(tokens: list[str], index: int) -> tuple[Optional[str], Any, int]:
    token = tokens[index]
    raw = token[2:]
    if not raw:
        return None, None, 1
    if raw.startswith("no-") or raw.startswith("no_"):
        key = _normalize_key(raw[3:])
        return key, False, 1
    if "=" in raw:
        key, value = raw.split("=", 1)
        return _normalize_key(key), _coerce_value(value), 1
    if index + 1 < len(tokens):
        next_token = tokens[index + 1]
        if not next_token.startswith("--"):
            return _normalize_key(raw), _coerce_value(next_token), 2
    return _normalize_key(raw), True, 1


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


def _merge_arg(args: Dict[str, Any], key: str, value: Any) -> None:
    if key not in args:
        args[key] = value
        return
    existing = args.get(key)
    if isinstance(existing, list):
        existing.append(value)
        return
    args[key] = [existing, value]
