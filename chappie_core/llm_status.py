"""Describe the configured LLM backend without loading a model.

The CLI status line is deliberately a lightweight diagnostic.  It must not
import a large ML stack or download a model just to render the menu, but it
must also not present a configured provider as usable when its local runtime
requirements are absent.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Mapping

from chappie_core.tool_resolution import resolve_tool


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def inspect_llm_runtime(config: Any) -> dict[str, Any]:
    """Return a cheap, deterministic availability summary for ``config.llm``.

    ``configured`` means the backend dependencies needed to enter the adapter
    are present.  It intentionally does not claim that a remote model is
    cached or that generation has succeeded; the explicit LLM doctor and the
    actual pipeline remain responsible for those checks.
    """

    llm = getattr(config, "llm", config)
    provider = str(getattr(llm, "provider", "none") or "none").strip().lower()
    result: dict[str, Any] = {
        "provider": provider,
        "state": "configured",
        "missing": [],
    }

    if provider == "none":
        result["state"] = "disabled"
        return result

    missing: list[str] = []
    if provider == "transformers":
        for module_name in ("transformers", "torch"):
            if not _module_available(module_name):
                missing.append(module_name)

        model_id = str(getattr(llm, "model_id", "") or "").strip()
        if not model_id:
            missing.append("model_id")
        else:
            model_candidate = Path(model_id).expanduser()
            if model_candidate.is_absolute() and not model_candidate.exists():
                missing.append("model")
    elif provider == "llama_cpp":
        binary = str(getattr(llm, "llama_cpp_binary", "llama-cli") or "llama-cli")
        try:
            binary_available = bool(resolve_tool(binary))
        except (OSError, ValueError):
            binary_available = False
        if not binary_available:
            missing.append(binary if binary else "llama-cli")

        model_path = str(getattr(llm, "model_path", "") or "").strip()
        if not model_path:
            missing.append("model_path")
        elif not Path(model_path).expanduser().is_file():
            missing.append("GGUF model")
    else:
        missing.append(f"provider:{provider or 'unknown'}")

    result["missing"] = missing
    if missing:
        result["state"] = "unavailable"
    return result


def format_llm_status(payload: Mapping[str, Any], language: str = "en") -> str:
    """Format the status payload for the status bar and live sidebar."""

    provider = str(payload.get("llm_provider") or "-")
    device = str(payload.get("llm_device") or "-")
    base = f"{provider}/{device}"
    if "llm_runtime_state" not in payload:
        return base

    state = str(payload.get("llm_runtime_state") or "configured").strip().lower()
    lang = str(language or "en").strip().lower()
    german = lang.startswith("de")
    if state == "disabled":
        note = "deaktiviert" if german else "disabled"
    elif state == "unavailable":
        missing = payload.get("llm_runtime_missing") or []
        missing_text = ", ".join(str(item) for item in missing if str(item).strip())
        note = "nicht verfügbar" if german else "unavailable"
        if missing_text:
            note += f": {missing_text}"
    else:
        note = "konfiguriert" if german else "configured"
    return f"{base} ({note})"
