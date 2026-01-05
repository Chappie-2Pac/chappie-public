#!/usr/bin/env python3
"""
Refine teaching units with an LLM (offline).
Strict mode: rewrite summaries without adding new facts.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chappie_core.settings_store import load_settings, normalize_language
from interfaces.llama_cpp_llm import LlamaCppLLM
from interfaces.llm_booster import run_booster
from interfaces.transformers_llm import TransformersLLM


DEFAULT_LANGUAGES = ["de", "en"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refine teaching units with an LLM")
    parser.add_argument("--input", required=True, help="Input JSONL with teaching units")
    parser.add_argument("--output", required=True, help="Output JSONL for refined units")
    parser.add_argument("--provider", choices=["llama_cpp", "transformers"], help="LLM provider")
    parser.add_argument("--model-path", help="GGUF model path for llama.cpp")
    parser.add_argument("--model-id", help="Model id for transformers")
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
    parser.add_argument("--languages", default="de,en", help="Comma-separated languages")
    parser.add_argument("--max-output-chars", type=int, default=2000)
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
    raise SystemExit("Missing or unsupported --provider.")


def _language_label(language: str) -> str:
    if language.startswith("de"):
        return "German"
    if language.startswith("en"):
        return "English"
    return language


def _build_prompt(language: str, instruction: str, source_text: str) -> str:
    label = _language_label(language)
    return (
        "You are a strict technical note taker.\n"
        "Rules:\n"
        "- Use ONLY facts present in the source text.\n"
        "- Prefer exact terminology or short phrases from the source.\n"
        "- Do NOT add new information.\n"
        "- Output bullet points with concrete facts, not vague summaries.\n\n"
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
) -> Tuple[Dict[str, object], bool]:
    instruction = str(unit.get("instruction") or "").strip()
    source_text = str(unit.get("input") or "").strip()
    original_output = str(unit.get("output") or "").strip()

    boosted_instruction, boost_result, boost_used = _maybe_boost_instruction(
        instruction,
        llm=llm,
        boost_mode=boost_mode,
        boost_use_llm=boost_use_llm,
        boost_settings=boost_settings,
        boost_language=boost_language,
        source_root=source_root,
    )
    prompt = _build_prompt(language, boosted_instruction, source_text)
    response = llm.generate(
        prompt,
        thinking_mode=thinking_mode,
        max_thinking_tokens=max_tokens,
        temperature=temperature,
        stop=None,
    )
    normalized = _normalize_bullets(response, max_output_chars)
    if not normalized:
        normalized = original_output
        fallback = True
    else:
        fallback = False

    refined = dict(unit)
    refined["language"] = language
    refined["output_original"] = original_output
    refined["output"] = normalized
    refined["refined_by"] = "llm"
    refined["refined_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    refined["refinement_fallback"] = fallback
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
    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    llm = _build_llm(args)
    languages = _split_languages(args.languages)
    settings = load_settings()
    boost_mode = _resolve_boost_mode(args.boost_mode, args.boost_use_llm)
    boost_language = normalize_language(args.boost_language or settings.get("language", "de"))
    boost_settings = _boost_settings_for_mode(boost_mode, settings)
    source_root = ROOT.resolve()

    total = 0
    written = 0
    fallbacks = 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as out:
        for unit in _iter_jsonl(input_path):
            total += 1
            for language in languages:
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
                )
                if fallback:
                    fallbacks += 1
                out.write(json.dumps(refined, ensure_ascii=False) + "\n")
                written += 1
            if args.max_units and total >= args.max_units:
                break

    print(f"[TeachLLM] Units read: {total}")
    print(f"[TeachLLM] Units written: {written}")
    if fallbacks:
        print(f"[TeachLLM] Fallback outputs: {fallbacks}")
    print(f"[TeachLLM] Output: {output_path.resolve()}")


if __name__ == "__main__":
    main()
