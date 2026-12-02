#!/usr/bin/env python3
"""
Refine teaching units with an LLM (offline).
Strict mode: rewrite summaries without adding new facts.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import re
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED, as_completed
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.access_guard import ensure_access_guard
from chappie_core.access_guard_ca import build_usage_callback
from chappie_core.log_router import LogRouter
from chappie_core.network_policy import load_network_policy
from chappie_core.settings_store import load_settings, normalize_language
from interfaces.llama_cpp_llm import LlamaCppLLM
from interfaces.llm_booster import run_booster
from interfaces.transformers_llm import TransformersLLM


DEFAULT_LANGUAGES = ["de", "en"]
OLLAMA_DEFAULT_URL = "http://localhost:11434"
OLLAMA_DEFAULT_SYSTEM_PROMPT = """
You are an expert AI engineering educator.
Extract structured teaching units from the provided content and return only the bullet points requested by the instruction.
"""
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
OPENAI_DEFAULT_SYSTEM_PROMPT = "You are a strict technical note taker."
OPENAI_DEFAULT_API = "responses"
OPENAI_DEFAULT_TIMEOUT = 600


def _resolve_openai_base_url(args: argparse.Namespace) -> str:
    return (
        args.openai_api_base
        or os.getenv("OPENAI_BASE_URL")
        or os.getenv("OPENAI_API_BASE")
        or OPENAI_DEFAULT_BASE_URL
    )


def _maybe_set_pytorch_cuda_alloc_conf(provider: str, device: str) -> None:
    if provider != "transformers":
        return
    if device not in {"cuda", "auto"}:
        return
    if os.environ.get("PYTORCH_CUDA_ALLOC_CONF"):
        return
    os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refine teaching units with an LLM")
    parser.add_argument("--input", required=True, help="Input JSONL with teaching units")
    parser.add_argument("--output", required=True, help="Output JSONL for refined units")
    parser.add_argument(
        "--provider",
        choices=["llama_cpp", "transformers", "ollama", "openai"],
        help="LLM provider",
    )
    parser.add_argument("--model-path", help="GGUF model path for llama.cpp")
    parser.add_argument("--model-id", help="Model id for transformers/Ollama/OpenAI")
    parser.add_argument(
        "--device",
        choices=["auto", "cpu", "cuda"],
        default="auto",
        help="Device hint for transformers backend (default: auto)",
    )
    parser.add_argument("--llama-binary", default="llama-cli", help="llama.cpp binary path")
    parser.add_argument("--context-length", type=int, default=4096)
    parser.add_argument("--gpu-layers", type=int, default=20)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--max-new-tokens", type=int, default=512)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--thinking-mode", default="fast", choices=["fast", "adaptive", "deep"])
    parser.add_argument("--max-units", type=int, default=0, help="Limit number of units")
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of parallel refinement workers (default: 1)",
    )
    parser.add_argument("--languages", default="de,en", help="Comma-separated languages")
    parser.add_argument("--max-output-chars", type=int, default=4000)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Append to existing output and skip already refined units",
    )
    parser.add_argument(
        "--boost-mode",
        choices=["off", "safe", "full", "auto"],
        default="auto",
        help="Boost mode for teaching refinement prompts (default: auto)",
    )
    parser.add_argument(
        "--boost-use-llm",
        action="store_true",
        help="Use the LLM to plan + generate boosted instructions",
    )
    parser.add_argument(
        "--boost-language",
        help="Override boost language (de/en)",
    )
    parser.add_argument(
        "--quantization",
        default="none",
        choices=["none", "4bit", "8bit"],
        help="Quantization mode for transformers backend",
    )
    parser.add_argument(
        "--max-gpu-memory-gb",
        type=float,
        help="Max GPU memory in GB for transformers device_map auto",
    )
    parser.add_argument(
        "--ollama-url",
        default=OLLAMA_DEFAULT_URL,
        help="Base URL for an Ollama HTTP server (default: http://localhost:11434)",
    )
    parser.add_argument(
        "--ollama-system-prompt",
        default=OLLAMA_DEFAULT_SYSTEM_PROMPT.strip(),
        help="System prompt to send when using the Ollama provider",
    )
    parser.add_argument(
        "--openai-api-base",
        default=None,
        help="OpenAI API base URL (default: https://api.openai.com/v1 or OPENAI_BASE_URL)",
    )
    parser.add_argument(
        "--openai-api",
        choices=["responses", "chat"],
        default=OPENAI_DEFAULT_API,
        help="OpenAI API surface to use (default: responses)",
    )
    parser.add_argument(
        "--openai-system-prompt",
        default=OPENAI_DEFAULT_SYSTEM_PROMPT,
        help="System prompt to send when using the OpenAI provider",
    )
    parser.add_argument(
        "--openai-timeout",
        type=int,
        default=OPENAI_DEFAULT_TIMEOUT,
        help="OpenAI request timeout in seconds (default: 600)",
    )
    parser.add_argument(
        "--openai-request-retries",
        type=int,
        default=2,
        help="Retry count for OpenAI requests on transient errors (default: 2)",
    )
    parser.add_argument(
        "--openai-retry-backoff",
        type=float,
        default=2.0,
        help="Backoff base seconds for OpenAI request retries (default: 2.0)",
    )
    parser.add_argument("--access-pass", help="Access guard passphrase")
    parser.add_argument(
        "--access-guard-mode",
        choices=["persistent", "session"],
        help="Access guard mode (persistent/session)",
    )
    parser.add_argument(
        "--require-quote",
        dest="require_quote",
        action="store_true",
        help="Require at least one verbatim quote from the source excerpt (default: on).",
    )
    parser.add_argument(
        "--allow-no-quote",
        dest="require_quote",
        action="store_false",
        help="Allow outputs without excerpt quotes (disables strict validation).",
    )
    parser.set_defaults(require_quote=True)
    parser.add_argument(
        "--quote-min-words",
        type=int,
        default=4,
        help="Minimum words required for a valid excerpt quote (default: 4).",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="Max retries when strict validation fails (default: 2).",
    )
    return parser.parse_args()


def _iter_jsonl(path: Path) -> Iterable[Dict[str, object]]:
    with path.open("r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _make_unit_key(unit_id: str, source_path: str, language: str) -> str:
    unit_id = (unit_id or "").strip()
    source_path = (source_path or "").strip()
    language = (language or "").strip().lower()
    if unit_id:
        return f"id:{unit_id}|lang:{language}"
    if source_path:
        return f"path:{source_path}|lang:{language}"
    return ""


def _load_resume_keys(path: Path) -> set[str]:
    seen: set[str] = set()
    if not path.exists():
        return seen
    for item in _iter_jsonl(path):
        language = str(item.get("language") or "").strip().lower()
        key = _make_unit_key(
            str(item.get("id") or ""),
            str(item.get("source_path") or item.get("source_file") or ""),
            language,
        )
        if key:
            seen.add(key)
    return seen


def _split_languages(value: str) -> List[str]:
    langs = []
    for item in value.split(","):
        item = item.strip().lower()
        if item:
            langs.append(item)
    return langs or list(DEFAULT_LANGUAGES)


def _resolve_boost_mode(mode: str, use_llm: bool) -> str:
    normalized = (mode or "").strip().lower()
    if normalized == "auto":
        return "safe" if use_llm else "off"
    if normalized in {"off", "safe", "full"}:
        return normalized
    return "off"


def _boost_settings_for_mode(mode: str, base_settings: Dict[str, object]) -> Dict[str, object]:
    settings = dict(base_settings)
    if mode == "safe":
        for key in [
            "booster_enable_memory",
            "booster_enable_project_files",
            "booster_enable_artifacts",
            "booster_enable_system",
            "booster_enable_commands",
            "booster_enable_git",
            "booster_enable_python_packages",
            "booster_enable_rkc_artifacts",
            "booster_enable_web",
        ]:
            settings[key] = False
    return settings


def _maybe_boost_instruction(
    instruction: str,
    *,
    llm,
    boost_mode: str,
    boost_use_llm: bool,
    boost_settings: Dict[str, object],
    boost_language: str,
    source_root: Path,
) -> Tuple[str, Optional[Dict[str, object]], bool]:
    if boost_mode == "off" or not boost_use_llm or llm is None:
        return instruction, None, False

    try:
        result = run_booster(
            instruction,
            llm=llm if boost_use_llm else None,
            settings=boost_settings,
            source_root=source_root,
            memory_manager=None,
            language=boost_language,
        )
    except Exception as exc:
        print(f"[TeachLLM] Boost failed: {exc}", file=sys.stderr)
        return instruction, None, False

    boosted_prompt = (result.get("boosted") or {}).get("boosted_prompt")
    if boosted_prompt:
        return str(boosted_prompt), result, True
    return instruction, result, False


def _build_llm(args: argparse.Namespace):
    class OllamaLLM:
        def __init__(self, model_id: str, url: str, system_prompt: str) -> None:
            self._model_id = model_id
            self._url = url.rstrip("/")
            self._system_prompt = system_prompt

        def generate(
            self,
            prompt: str,
            *,
            thinking_mode: str,
            max_thinking_tokens: int,
            temperature: float,
            stop: Optional[List[str]],
        ) -> str:
            payload: Dict[str, object] = {
                "model": self._model_id,
                "prompt": prompt,
                "system": self._system_prompt,
                "stream": False,
            }
            if temperature is not None:
                payload["temperature"] = temperature
            response = requests.post(
                f"{self._url}/api/generate",
                json=payload,
                timeout=600,
                allow_redirects=False,
            )
            response.raise_for_status()
            return response.json().get("response", "") or ""

    class OpenAILLM:
        def __init__(
            self,
            model_id: str,
            api_key: str,
            base_url: str,
            api: str,
            system_prompt: str,
            timeout: int,
            max_retries: int,
            retry_backoff: float,
        ) -> None:
            self._model_id = model_id
            self._api_key = api_key
            self._base_url = base_url.rstrip("/")
            self._api = api
            self._system_prompt = system_prompt
            self._timeout = timeout
            self._max_retries = max(0, max_retries)
            self._retry_backoff = max(0.0, retry_backoff)

        def _headers(self) -> Dict[str, str]:
            return {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            }

        def _post(self, path: str, payload: Dict[str, object]) -> Dict[str, object]:
            url = f"{self._base_url}{path}"
            last_error: Optional[str] = None
            for attempt in range(self._max_retries + 1):
                try:
                    response = requests.post(
                        url,
                        headers=self._headers(),
                        json=payload,
                        timeout=self._timeout,
                        allow_redirects=False,
                    )
                except requests.RequestException as exc:
                    last_error = f"OpenAI request failed: {exc}"
                    if attempt < self._max_retries:
                        time.sleep(self._retry_backoff * (attempt + 1))
                        continue
                    raise RuntimeError(last_error) from exc
                if response.status_code in (429,) or response.status_code >= 500:
                    last_error = f"OpenAI request failed ({response.status_code})."
                    if attempt < self._max_retries:
                        time.sleep(self._retry_backoff * (attempt + 1))
                        continue
                if response.status_code >= 400:
                    snippet = response.text[:500].strip()
                    raise RuntimeError(
                        f"OpenAI request failed ({response.status_code}): {snippet}"
                    )
                try:
                    return response.json()
                except ValueError as exc:
                    raise RuntimeError("OpenAI returned non-JSON response.") from exc
            raise RuntimeError(last_error or "OpenAI request failed after retries.")

        def _parse_responses(self, data: Dict[str, object]) -> str:
            output_text = data.get("output_text")
            if output_text:
                return str(output_text)
            outputs = data.get("output") or []
            for item in outputs:
                for content in (item.get("content") or []):
                    text = content.get("text") or content.get("output_text")
                    if text:
                        return str(text)
            return ""

        def _parse_chat(self, data: Dict[str, object]) -> str:
            choices = data.get("choices") or []
            if not choices:
                return ""
            message = (choices[0] or {}).get("message") or {}
            return str(message.get("content") or "")

        def generate(
            self,
            prompt: str,
            *,
            thinking_mode: str,
            max_thinking_tokens: int,
            temperature: float,
            stop: Optional[List[str]],
        ) -> str:
            if self._api == "responses":
                messages: List[Dict[str, object]] = []
                if self._system_prompt:
                    messages.append(
                        {
                            "role": "system",
                            "content": [{"type": "text", "text": self._system_prompt}],
                        }
                    )
                messages.append(
                    {"role": "user", "content": [{"type": "text", "text": prompt}]}
                )
                payload: Dict[str, object] = {
                    "model": self._model_id,
                    "input": messages,
                }
                if temperature is not None:
                    payload["temperature"] = temperature
                if max_thinking_tokens:
                    payload["max_output_tokens"] = max_thinking_tokens
                if stop:
                    payload["stop"] = stop
                data = self._post("/responses", payload)
                return self._parse_responses(data)

            messages_chat: List[Dict[str, str]] = []
            if self._system_prompt:
                messages_chat.append({"role": "system", "content": self._system_prompt})
            messages_chat.append({"role": "user", "content": prompt})
            payload_chat: Dict[str, object] = {
                "model": self._model_id,
                "messages": messages_chat,
            }
            if temperature is not None:
                payload_chat["temperature"] = temperature
            if max_thinking_tokens:
                payload_chat["max_tokens"] = max_thinking_tokens
            if stop:
                payload_chat["stop"] = stop
            data = self._post("/chat/completions", payload_chat)
            return self._parse_chat(data)

    provider = args.provider
    if provider == "llama_cpp":
        if not args.model_path:
            raise SystemExit("Missing --model-path for llama_cpp.")
        return LlamaCppLLM(
            model_path=args.model_path,
            binary_path=args.llama_binary,
            context_length=args.context_length,
            gpu_layers=args.gpu_layers,
            threads=args.threads,
            max_new_tokens=args.max_new_tokens,
            temperature=args.temperature,
        )
    if provider == "transformers":
        if not args.model_id:
            raise SystemExit("Missing --model-id for transformers.")
        return TransformersLLM(
            model_id=args.model_id,
            device=args.device,
            torch_dtype="auto",
            quantization=args.quantization,
            max_gpu_memory_gb=args.max_gpu_memory_gb,
            max_new_tokens=args.max_new_tokens,
            temperature=args.temperature,
        )
    if provider == "ollama":
        if not args.model_id:
            raise SystemExit("Missing --model-id for ollama.")
        return OllamaLLM(
            model_id=args.model_id,
            url=args.ollama_url,
            system_prompt=args.ollama_system_prompt,
        )
    if provider == "openai":
        if not args.model_id:
            raise SystemExit("Missing --model-id for openai.")
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise SystemExit("Missing OPENAI_API_KEY for openai provider.")
        base_url = _resolve_openai_base_url(args)
        return OpenAILLM(
            model_id=args.model_id,
            api_key=api_key,
            base_url=base_url,
            api=args.openai_api,
            system_prompt=args.openai_system_prompt,
            timeout=args.openai_timeout,
            max_retries=args.openai_request_retries,
            retry_backoff=args.openai_retry_backoff,
        )
    raise SystemExit("Missing or unsupported --provider.")


def _language_label(language: str) -> str:
    if language.startswith("de"):
        return "German"
    if language.startswith("en"):
        return "English"
    return language


def _build_prompt(
    language: str,
    instruction: str,
    source_text: str,
    *,
    strict: bool,
    quote_min_words: int,
) -> str:
    label = _language_label(language)
    strict_block = ""
    if strict:
        strict_block = (
            "STRICT VALIDATION:\n"
            f"- You MUST include at least one direct quote of {quote_min_words}+ words from the source text.\n"
            "- Use double quotes for the excerpt and keep wording exactly as in the source.\n"
            "- If you cannot comply, return the best possible bullet list with an exact quote anyway.\n\n"
        )
    return (
        "You are a strict technical note taker.\n"
        "Rules:\n"
        "- Use ONLY facts present in the source text.\n"
        "- Prefer exact terminology or short phrases from the source.\n"
        "- Do NOT add new information.\n"
        "- Output bullet points with concrete facts, not vague summaries.\n"
        "- Include at least one verbatim excerpt in DOUBLE QUOTES from the source text.\n"
        "- Use the exact wording inside quotes (no ellipses, no paraphrase).\n"
        "- Include a bullet that starts with 'Quote:' followed by the verbatim excerpt.\n"
        "- Keep details (numbers, names, steps) intact.\n\n"
        f"{strict_block}"
        f"Language: {label}\n"
        f"Instruction: {instruction}\n"
        "Source text:\n"
        f"{source_text}\n"
        "\n"
        "Return bullet points now."
    )


def _normalize_bullets(text: str, max_chars: int) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    bullets = []
    for line in lines:
        if line.startswith(("-", "*")):
            bullets.append(line)
        else:
            bullets.append(f"- {line}")
    payload = "\n".join(bullets)
    if max_chars > 0 and len(payload) > max_chars:
        payload = payload[:max_chars].rstrip()
    return payload


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(cleaned.split()).strip().lower()


def _extract_quotes(text: str, min_words: int) -> List[str]:
    if not text:
        return []
    patterns = [
        r'"([^"]+)"',
        r"“([^”]+)”",
        r"„([^“]+)“",
        r"'([^']+)'",
    ]
    quotes: List[str] = []
    for pattern in patterns:
        for match in re.findall(pattern, text):
            cleaned = " ".join(match.split()).strip()
            if not cleaned:
                continue
            if len(cleaned.split()) < min_words:
                continue
            quotes.append(cleaned)
    for line in text.splitlines():
        stripped = line.strip().lstrip("-*").strip()
        match = re.match(r"(?i)^(quote|source|excerpt)[:\\-]\\s*(.+)$", stripped)
        if not match:
            continue
        candidate = match.group(2).strip().strip('"')
        cleaned = " ".join(candidate.split()).strip()
        if not cleaned or len(cleaned.split()) < min_words:
            continue
        quotes.append(cleaned)
    return quotes


def _has_excerpt_quote(output: str, excerpt: str, min_words: int) -> bool:
    if not output or not excerpt:
        return False
    excerpt_norm = _normalize_text(excerpt)
    for quote in _extract_quotes(output, min_words):
        quote_norm = _normalize_text(quote)
        if quote_norm and quote_norm in excerpt_norm:
            return True
    return False


def _extractive_fallback(excerpt: str, max_output_chars: int, min_words: int) -> str:
    if not excerpt:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", excerpt.strip())
    bullets: List[str] = []
    for sentence in sentences:
        cleaned = " ".join(sentence.split()).strip()
        if not cleaned:
            continue
        if len(cleaned.split()) < min_words:
            continue
        bullets.append(f'- "{cleaned}"')
        if len(bullets) >= 3:
            break
    return _normalize_bullets("\n".join(bullets), max_output_chars)


def _resolve_instruction(unit: Dict[str, object]) -> str:
    instruction = str(unit.get("instruction") or "").strip()
    if instruction:
        return instruction
    parts: List[str] = []
    topic = str(unit.get("topic") or "").strip()
    if topic:
        parts.append(f"Topic: {topic}.")
    unit_type = str(unit.get("type") or "").strip()
    if unit_type:
        parts.append(f"Type: {unit_type}.")
    core_idea = str(unit.get("core_idea") or "").strip()
    if core_idea:
        parts.append(f"Core idea: {core_idea}.")
    key_points = unit.get("key_points")
    if isinstance(key_points, list):
        points = [str(p).strip() for p in key_points if str(p).strip()]
        if points:
            parts.append("Key points: " + "; ".join(points))
    why = str(unit.get("why_it_matters") or "").strip()
    if why:
        parts.append(f"Why it matters: {why}.")
    tools = unit.get("tools")
    if isinstance(tools, list):
        items = [str(t).strip() for t in tools if str(t).strip()]
        if items:
            parts.append("Tools: " + ", ".join(items))
    instruction = " ".join(parts).strip()
    if not instruction:
        instruction = "Summarize the source excerpt into precise bullet points."
    return instruction


def _resolve_source_text(unit: Dict[str, object]) -> str:
    for key in ["input", "source_excerpt", "source_text", "text", "content"]:
        value = str(unit.get(key) or "").strip()
        if value:
            return value
    parts: List[str] = []
    core_idea = str(unit.get("core_idea") or "").strip()
    if core_idea:
        parts.append(core_idea)
    key_points = unit.get("key_points")
    if isinstance(key_points, list):
        parts.extend([str(p).strip() for p in key_points if str(p).strip()])
    why = str(unit.get("why_it_matters") or "").strip()
    if why:
        parts.append(why)
    return "\n".join(parts).strip()


def _refine_unit(
    llm,
    unit: Dict[str, object],
    *,
    language: str,
    thinking_mode: str,
    max_tokens: int,
    temperature: float,
    max_output_chars: int,
    boost_mode: str,
    boost_use_llm: bool,
    boost_settings: Dict[str, object],
    boost_language: str,
    source_root: Path,
    require_quote: bool,
    quote_min_words: int,
    max_retries: int,
) -> Tuple[Dict[str, object], bool]:
    instruction = _resolve_instruction(unit)
    source_text = _resolve_source_text(unit)
    original_output = str(unit.get("output") or "").strip()
    excerpt_text = str(unit.get("source_excerpt") or source_text or "").strip()

    boosted_instruction, boost_result, boost_used = _maybe_boost_instruction(
        instruction,
        llm=llm,
        boost_mode=boost_mode,
        boost_use_llm=boost_use_llm,
        boost_settings=boost_settings,
        boost_language=boost_language,
        source_root=source_root,
    )
    normalized = ""
    fallback = False
    attempts = 0
    quote_ok = True
    error: Optional[str] = None
    min_words = max(1, quote_min_words)
    if excerpt_text:
        min_words = min(min_words, max(1, len(excerpt_text.split())))

    for attempt in range(max(1, max_retries + 1)):
        attempts = attempt + 1
        prompt = _build_prompt(
            language,
            boosted_instruction,
            source_text,
            strict=attempt > 0,
            quote_min_words=min_words,
        )
        try:
            response = llm.generate(
                prompt,
                thinking_mode=thinking_mode,
                max_thinking_tokens=max_tokens,
                temperature=temperature,
                stop=None,
            )
        except Exception as exc:
            error = f"llm_error:{exc.__class__.__name__}"
            print(f"[TeachLLM] LLM error: {exc}", file=sys.stderr)
            continue
        normalized = _normalize_bullets(response, max_output_chars)
        if not normalized or normalized.strip().upper() == "FAILED":
            error = "empty_output"
            continue
        if require_quote:
            quote_ok = _has_excerpt_quote(normalized, excerpt_text, min_words)
            if not quote_ok:
                error = "missing_quote"
                continue
        error = None
        break

    fallback_kind = ""
    if not normalized or (require_quote and not quote_ok):
        fallback = True
        error = error or "fallback"
        extractive = _extractive_fallback(excerpt_text, max_output_chars, min_words)
        if extractive:
            normalized = extractive
            fallback_kind = "extractive_fallback"
        elif original_output:
            normalized = original_output
            fallback_kind = "original_output"
        else:
            normalized = ""
            fallback_kind = "empty"
        # The previous value described the failed LLM attempt, not the actual
        # output that will be consumed downstream.  Recompute it after the
        # fallback so the provenance flag cannot claim a quote that is absent.
        quote_ok = (
            _has_excerpt_quote(normalized, excerpt_text, min_words)
            if require_quote
            else True
        )

    refined = dict(unit)
    refined["language"] = language
    refined["output_original"] = original_output
    refined["output"] = normalized
    refined["refined_by"] = "llm" if not fallback else fallback_kind
    refined["refined_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    refined["refinement_fallback"] = fallback
    refined["refinement_attempts"] = attempts
    refined["refinement_quote_ok"] = bool(quote_ok)
    if fallback:
        refined["refinement_fallback_kind"] = fallback_kind
    if error:
        refined["refinement_error"] = error
    if boost_mode != "off":
        boosted = (boost_result or {}).get("boosted") or {}
        refined["boost"] = {
            "mode": boost_mode,
            "used": boost_used,
            "warnings": boosted.get("warnings") or [],
            "missing_info": boosted.get("missing_info") or [],
            "assumptions": boosted.get("assumptions") or [],
        }
    return refined, fallback


def main() -> None:
    args = parse_args()
    _maybe_set_pytorch_cuda_alloc_conf(args.provider, args.device)
    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    settings = load_settings()
    provider = (args.provider or "").strip().lower()
    if provider in {"ollama", "openai"}:
        log_router = LogRouter.from_settings(settings)
        ensure_access_guard(
            settings=settings,
            internet_enabled=True,
            passphrase=args.access_pass,
            mode=args.access_guard_mode,
        )
        cert_id = os.environ.get("CHAPPIE_ACCESS_CERT")
        usage_callback = build_usage_callback(settings, cert_id)
        policy = load_network_policy(
            settings,
            security_logger=log_router.log_security,
            usage_callback=usage_callback,
        )
        if provider == "ollama":
            safe_url, reason = policy.check_url(
                args.ollama_url,
                context="refine_teaching_units_ollama",
                action="network.request",
            )
            if not safe_url:
                raise SystemExit(f"Ollama URL blocked by network policy: {reason}")
            args.ollama_url = safe_url
        else:
            base_url = _resolve_openai_base_url(args)
            safe_url, reason = policy.check_url(
                base_url,
                context="refine_teaching_units_openai",
                action="network.request",
            )
            if not safe_url:
                raise SystemExit(f"OpenAI base URL blocked by network policy: {reason}")
            args.openai_api_base = safe_url

    llm = _build_llm(args)
    languages = _split_languages(args.languages)
    workers = max(1, args.workers)
    if workers > 1 and args.provider in {"transformers", "llama_cpp"}:
        print(
            "[TeachLLM] Warning: forcing --workers=1 for thread-unsafe providers.",
            file=sys.stderr,
        )
        workers = 1
    boost_mode = _resolve_boost_mode(args.boost_mode, args.boost_use_llm)
    boost_language = normalize_language(args.boost_language or settings.get("language", "de"))
    boost_settings = _boost_settings_for_mode(boost_mode, settings)
    source_root = ROOT.resolve()

    total = 0
    written = 0
    fallbacks = 0
    skipped = 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    resume_keys = _load_resume_keys(output_path) if args.resume else set()
    write_mode = "a" if args.resume and output_path.exists() else "w"
    with output_path.open(write_mode, encoding="utf-8") as out:
        if workers == 1:
            for unit in _iter_jsonl(input_path):
                total += 1
                for language in languages:
                    unit_key = _make_unit_key(
                        str(unit.get("id") or ""),
                        str(unit.get("source_path") or unit.get("source_file") or ""),
                        language,
                    )
                    if resume_keys and unit_key and unit_key in resume_keys:
                        skipped += 1
                        continue
                    refined, fallback = _refine_unit(
                        llm,
                        unit,
                        language=language,
                        thinking_mode=args.thinking_mode,
                        max_tokens=args.max_new_tokens,
                        temperature=args.temperature,
                        max_output_chars=args.max_output_chars,
                        boost_mode=boost_mode,
                        boost_use_llm=args.boost_use_llm,
                        boost_settings=boost_settings,
                        boost_language=boost_language,
                        source_root=source_root,
                        require_quote=args.require_quote,
                        quote_min_words=args.quote_min_words,
                        max_retries=args.max_retries,
                    )
                    if fallback:
                        fallbacks += 1
                    out.write(json.dumps(refined, ensure_ascii=False) + "\n")
                    written += 1
                if args.max_units and total >= args.max_units:
                    break
        else:
            pending = set()

            def _submit(unit: Dict[str, object], language: str):
                return executor.submit(
                    _refine_unit,
                    llm,
                    unit,
                    language=language,
                    thinking_mode=args.thinking_mode,
                    max_tokens=args.max_new_tokens,
                    temperature=args.temperature,
                    max_output_chars=args.max_output_chars,
                    boost_mode=boost_mode,
                    boost_use_llm=args.boost_use_llm,
                    boost_settings=boost_settings,
                    boost_language=boost_language,
                    source_root=source_root,
                    require_quote=args.require_quote,
                    quote_min_words=args.quote_min_words,
                    max_retries=args.max_retries,
                )

            with ThreadPoolExecutor(max_workers=workers) as executor:
                for unit in _iter_jsonl(input_path):
                    total += 1
                    for language in languages:
                        unit_key = _make_unit_key(
                            str(unit.get("id") or ""),
                            str(unit.get("source_path") or unit.get("source_file") or ""),
                            language,
                        )
                        if resume_keys and unit_key and unit_key in resume_keys:
                            skipped += 1
                            continue
                        pending.add(_submit(unit, language))
                        if len(pending) >= workers * 2:
                            done, pending = wait(pending, return_when=FIRST_COMPLETED)
                            for future in done:
                                refined, fallback = future.result()
                                if fallback:
                                    fallbacks += 1
                                out.write(json.dumps(refined, ensure_ascii=False) + "\n")
                                written += 1
                    if args.max_units and total >= args.max_units:
                        break

                for future in as_completed(pending):
                    refined, fallback = future.result()
                    if fallback:
                        fallbacks += 1
                    out.write(json.dumps(refined, ensure_ascii=False) + "\n")
                    written += 1

    print(f"[TeachLLM] Units read: {total}")
    print(f"[TeachLLM] Units written: {written}")
    if skipped:
        print(f"[TeachLLM] Units skipped (resume): {skipped}")
    if fallbacks:
        print(f"[TeachLLM] Fallback outputs: {fallbacks}")
    print(f"[TeachLLM] Output: {output_path.resolve()}")


if __name__ == "__main__":
    main()
