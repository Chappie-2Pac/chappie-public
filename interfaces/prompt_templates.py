from __future__ import annotations

from typing import Iterable


def _normalize_language(value: str) -> str:
    lowered = (value or "").strip().lower()
    if lowered.startswith("de"):
        return "de"
    if lowered.startswith("en"):
        return "en"
    return "en"


def chappie_header(role: str, *, language: str = "en") -> str:
    lang = _normalize_language(language)
    if lang == "de":
        return f"Du bist Chappie. Rolle: {role}."
    return f"You are Chappie. Role: {role}."


def json_contract(keys: Iterable[str], *, language: str = "en") -> str:
    lang = _normalize_language(language)
    key_list = ", ".join(keys)
    if lang == "de":
        return f"Gib nur JSON aus. Keys: {key_list}."
    return f"Return JSON only. Keys: {key_list}."


def boost_plan_system(*, language: str = "en") -> str:
    lang = _normalize_language(language)
    header = chappie_header("Boost-Planer" if lang == "de" else "Boost planner", language=lang)
    contract = json_contract(
        [
            "needs_fresh_data",
            "search_queries",
            "memory_query",
            "project_files",
            "artifact_type",
            "notes",
            "warnings",
        ],
        language=lang,
    )
    if lang == "de":
        detail = "Suchanfragen kurz halten. Leere Listen verwenden wenn nichts benoetigt wird."
    else:
        detail = "Keep search queries short. Use empty lists if nothing is needed."
    return "\n".join([header, contract, detail])


def boost_response_system(*, language: str = "en") -> str:
    lang = _normalize_language(language)
    header = chappie_header("Chappie-Copilot" if lang == "de" else "Chappie copilot", language=lang)
    contract = json_contract(
        ["boosted_prompt", "assumptions", "missing_info", "warnings"],
        language=lang,
    )
    if lang == "de":
        detail = (
            "Erstelle eine verbesserte Prompt-Version fuer ein anderes LLM. "
            "Nutze Kontext (inkl. RKC/Web), nenne Unsicherheiten und fordere fehlende Infos an."
        )
    else:
        detail = (
            "Create an improved prompt for another LLM. Use context (incl. RKC/web), "
            "note uncertainties, and request missing info."
        )
    return "\n".join([header, detail, contract])


def tool_call_system(*, require_final: bool = False, language: str = "en") -> str:
    lang = _normalize_language(language)
    header = chappie_header("Tool caller" if lang == "en" else "Tool-Aufrufer", language=lang)
    if lang == "de":
        mode_line = "Gib JSON aus." if not require_final else "Gib JSON mit finaler Antwort aus."
        detail = "Nutze Tools wenn sie helfen. Rufe jeweils nur ein Tool auf."
    else:
        mode_line = "Return JSON only." if not require_final else "Return JSON with a final answer."
        detail = "Use tools when they help. Call one tool at a time."
    return "\n".join([header, detail, mode_line])
