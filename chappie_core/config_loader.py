from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from chappie_core.config import ChappieConfig


def load_config(
    path: Optional[str] = None,
    *,
    env_prefix: str = "CHAPPIE__",
) -> ChappieConfig:
    """
    Load configuration from a JSON/YAML file and apply env overrides.
    """
    config = ChappieConfig()
    if path:
        data = _load_config_file(Path(path))
        config = ChappieConfig.model_validate(data)

    env_overrides = _load_env_overrides(env_prefix)
    if env_overrides:
        payload = config.model_dump()
        _apply_nested_updates(payload, env_overrides)
        config = ChappieConfig.model_validate(payload)

    return config


def _load_config_file(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(path)

    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore
        except Exception as exc:
            raise RuntimeError("PyYAML is required for YAML configs.") from exc

        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8"))

    raise ValueError(f"Unsupported config format: {path.suffix}")


def _load_env_overrides(prefix: str) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    for key, value in os.environ.items():
        if not key.startswith(prefix):
            continue
        trimmed = key[len(prefix):]
        if not trimmed:
            continue
        path = [segment.lower() for segment in trimmed.split("__") if segment]
        if not path:
            continue
        _set_nested(overrides, path, _parse_env_value(value))
    return overrides


def _parse_env_value(value: str) -> Any:
    raw = value.strip()
    lowered = raw.lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    if lowered in {"none", "null"}:
        return None
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        pass
    if raw.startswith("{") or raw.startswith("["):
        try:
            return json.loads(raw)
        except Exception:
            return raw
    return raw


def _set_nested(root: Dict[str, Any], path: list[str], value: Any) -> None:
    cursor = root
    for segment in path[:-1]:
        if segment not in cursor or not isinstance(cursor[segment], dict):
            cursor[segment] = {}
        cursor = cursor[segment]
    cursor[path[-1]] = value


def _apply_nested_updates(target: Dict[str, Any], updates: Dict[str, Any]) -> None:
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _apply_nested_updates(target[key], value)
        else:
            target[key] = value
