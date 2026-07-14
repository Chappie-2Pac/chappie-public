from __future__ import annotations

import base64
import json
import re
from typing import Any, Dict, Optional, Tuple


GIBBER_PREFIX = "GIBBER_LINK:"
HUMAN_PREFIX = "HUMAN:"


def encode_payload(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    token = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")
    return token


def decode_payload(token: str) -> Optional[Dict[str, Any]]:
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        payload = json.loads(raw)
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def build_sender_prompt(boosted_prompt: str, language: str) -> str:
    if language.startswith("de"):
        return (
            "Du bist ein LLM, das zwei Kanaele ausgibt: eine kurze Antwort "
            "fuer Menschen und ein komprimiertes JSON fuer andere LLMs.\n"
            "Gib exakt folgendes Format aus:\n"
            f"{GIBBER_PREFIX}<base64-json>\n"
            f"{HUMAN_PREFIX}\n"
            "<human response>\n\n"
            "JSON Keys: summary, steps, questions, confidence.\n\n"
            f"Aufgabe:\n{boosted_prompt}"
        )
    return (
        "You are an LLM that outputs two channels: a short human response "
        "and a compressed JSON for other LLMs.\n"
        "Use this exact format:\n"
        f"{GIBBER_PREFIX}<base64-json>\n"
        f"{HUMAN_PREFIX}\n"
        "<human response>\n\n"
        "JSON Keys: summary, steps, questions, confidence.\n\n"
        f"Task:\n{boosted_prompt}"
    )


def build_receiver_prompt(payload: Dict[str, Any], language: str) -> str:
    if language.startswith("de"):
        return (
            "Du bist ein LLM. Dekodiere das strukturierte JSON und liefere "
            "eine klare, kurze Antwort fuer Menschen.\n\n"
            f"JSON:\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n"
        )
    return (
        "You are an LLM. Decode the structured JSON and provide a clear, "
        "short answer for humans.\n\n"
        f"JSON:\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n"
    )


def parse_gibber_response(text: str) -> Tuple[Optional[str], Optional[Dict[str, Any]], str]:
    raw = text or ""
    token = None
    human = raw
    match = re.search(rf"{re.escape(GIBBER_PREFIX)}(.*)", raw)
    if match:
        token = match.group(1).strip().splitlines()[0]
    if HUMAN_PREFIX in raw:
        human = raw.split(HUMAN_PREFIX, 1)[1].strip()
    payload = decode_payload(token) if token else None
    return token, payload, human
