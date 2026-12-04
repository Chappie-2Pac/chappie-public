#!/usr/bin/env python3
"""
Minimal transformers backend wiring.
Runs a basic causal LM fine-tune when dependencies are available.
Falls back to stub metadata for missing dependencies or dry runs.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Dict, Optional, Set


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transformers training backend")
    parser.add_argument("--dataset", required=True, help="JSONL dataset path")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--model-id", default="transformers-stub", help="Model id or local path")
    parser.add_argument("--dry-run", action="store_true", help="Only validate dependencies")
    parser.add_argument("--allow-cpu", action="store_true", help="Allow CPU fallback")
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="Allow model/tokenizer downloads (default: local files only)",
    )
    parser.add_argument("--max-seq-length", type=int, default=1024, help="Max sequence length")
    parser.add_argument("--batch-size", type=int, default=1, help="Per-device batch size")
    parser.add_argument("--grad-accum", type=int, default=16, help="Gradient accumulation steps")
    parser.add_argument("--epochs", type=int, default=3, help="Training epochs")
    parser.add_argument("--learning-rate", type=float, default=2e-4, help="Learning rate")
    parser.add_argument(
        "--attn-implementation",
        choices=["auto", "sdpa", "flash_attention_2", "eager"],
        default="auto",
        help="Attention backend override (default: auto).",
    )
    parser.add_argument(
        "--sdpa-kernel",
        choices=["auto", "math", "flash", "mem_efficient"],
        default="auto",
        help="Force SDPA kernel selection when supported (default: auto).",
    )
    parser.add_argument(
        "--enable-xformers",
        action="store_true",
        help="Enable xFormers memory-efficient attention if available.",
    )
    parser.add_argument("--max-steps", type=int, default=0, help="Max training steps (0 = epochs)")
    parser.add_argument("--logging-steps", type=int, default=10, help="Logging interval")
    parser.add_argument("--save-steps", type=int, default=250, help="Save interval")
    parser.add_argument("--save-total-limit", type=int, default=2, help="Max checkpoints to keep")
    parser.add_argument(
        "--precision",
        choices=["auto", "fp32", "fp16", "bf16"],
        default="auto",
        help="Training precision (default: auto)",
    )
    parser.add_argument(
        "--determinism",
        choices=["off", "soft", "hard"],
        default="off",
        help="Determinism mode (off, soft=warn, hard=error).",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        default=0,
        help="Limit dataset records (0 = all)",
    )
    parser.add_argument(
        "--min-text-chars",
        type=int,
        default=0,
        help="Drop records shorter than this character count (0 = keep all).",
    )
    parser.add_argument(
        "--dedup-text",
        action="store_true",
        help="Drop duplicate formatted text records (memory heavy on huge datasets).",
    )
    parser.add_argument(
        "--group-by-length",
        action="store_true",
        help="Group sequences by length for faster training (disabled with curriculum).",
    )
    parser.add_argument(
        "--chat-template",
        choices=["auto", "off"],
        default="auto",
        help="Use tokenizer chat template when available (default: auto).",
    )
    parser.add_argument(
        "--text-mode",
        choices=["raw", "inst"],
        default="raw",
        help="How to handle text-only records (raw or inst).",
    )
    parser.add_argument(
        "--strip-source-excerpt",
        action="store_true",
        help="Strip the Source excerpt section from text-only records.",
    )
    parser.add_argument(
        "--system-prompt",
        default="You are a precise, technical AI assistant.",
        help="System prompt for chat-template formatting.",
    )
    parser.add_argument(
        "--curriculum-mode",
        choices=["off", "difficulty", "topic", "topic-difficulty", "rkc"],
        default="off",
        help="Order records for curriculum training (default: off).",
    )
    parser.add_argument(
        "--curriculum-difficulty-order",
        choices=["easy-first", "hard-first"],
        default="easy-first",
        help="Difficulty ordering when curriculum mode uses difficulty.",
    )
    parser.add_argument(
        "--shuffle",
        dest="shuffle",
        action="store_true",
        help="Shuffle training data (default: on unless curriculum ordering is enabled).",
    )
    parser.add_argument(
        "--no-shuffle",
        dest="shuffle",
        action="store_false",
        help="Disable shuffling to preserve curriculum ordering.",
    )
    parser.set_defaults(shuffle=None)
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for training.",
    )
    parser.add_argument(
        "--dataloader-num-workers",
        type=int,
        default=None,
        help="DataLoader workers (default: auto; determinism sets 0).",
    )
    parser.add_argument(
        "--dataloader-pin-memory",
        dest="dataloader_pin_memory",
        action="store_true",
        help="Enable DataLoader pin_memory.",
    )
    parser.add_argument(
        "--no-dataloader-pin-memory",
        dest="dataloader_pin_memory",
        action="store_false",
        help="Disable DataLoader pin_memory.",
    )
    parser.set_defaults(dataloader_pin_memory=None)
    parser.add_argument(
        "--dataloader-persistent-workers",
        dest="dataloader_persistent_workers",
        action="store_true",
        help="Enable DataLoader persistent_workers.",
    )
    parser.add_argument(
        "--no-dataloader-persistent-workers",
        dest="dataloader_persistent_workers",
        action="store_false",
        help="Disable DataLoader persistent_workers.",
    )
    parser.set_defaults(dataloader_persistent_workers=None)
    return parser.parse_args()


def _write_meta(output_dir: Path, payload: Dict[str, object], *, name: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    meta_path = output_dir / name
    meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[TransformersTrain] Wrote metadata: {meta_path}")


def _hash_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _apply_determinism(mode: str, seed: int) -> None:
    if mode == "off":
        return
    os.environ.setdefault("PYTHONHASHSEED", str(seed))
    if os.environ.get("PYTHONHASHSEED") != str(seed):
        print(
            "[TransformersTrain] WARNING: PYTHONHASHSEED must be set at process start for full determinism.",
            file=sys.stderr,
        )
    if mode == "hard":
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":16:8")
    try:
        import numpy as np
    except Exception:
        np = None
    random.seed(seed)
    if np is not None:
        np.random.seed(seed)


def _deps_available() -> bool:
    try:
        import transformers  # noqa: F401
        import datasets  # noqa: F401
        import torch  # noqa: F401
    except Exception:
        return False
    return True


def _run_stub(dataset_path: Path, output_dir: Path, model_id: str, reason: str) -> None:
    payload = {
        "model_id": model_id,
        "dataset_path": str(dataset_path),
        "status": "stub",
        "reason": reason,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_meta(output_dir, payload, name="train_transformers_stub.json")


def _is_cuda_oom(exc: BaseException) -> bool:
    """Recognize CUDA memory failures without importing torch at module load."""

    message = str(exc).lower()
    return (
        "cuda out of memory" in message
        or "cuda error: out of memory" in message
        or "cublas_status_alloc_failed" in message
        or ("out of memory" in message and "cuda" in message)
    )


def _report_cuda_oom(output_dir: Path, model_id: str, exc: BaseException) -> None:
    message = (
        "GPU memory exhausted while loading or training the Transformers model. "
        "Use a smaller/local quantized model, reduce sequence/batch size, or use "
        "the Unsloth 4-bit path; Chappie does not silently fall back to CPU."
    )
    print(f"[TransformersTrain] ERROR: {message}", file=sys.stderr)
    _write_meta(
        output_dir,
        {
            "model_id": model_id,
            "status": "failed",
            "reason": "cuda_oom",
            "error": str(exc),
        },
        name="train_transformers_failure.json",
    )


def _strip_source_excerpt(text: str) -> str:
    marker = "Source excerpt:"
    idx = text.find(marker)
    if idx == -1:
        return text
    return text[:idx].rstrip()


def _base_record(example: Dict[str, object]) -> Dict[str, str]:
    if "instruction" in example:
        instruction = str(example.get("instruction") or "").strip()
        user_input = str(example.get("input") or "").strip()
        output = str(example.get("output") or "").strip()
        if not instruction:
            return {"text": ""}
        return {
            "instruction": instruction,
            "input": user_input,
            "output": output,
        }

    text = str(example.get("text") or "").strip()
    if not text:
        return {"text": ""}
    return {"text": text}


def _format_record(
    example: Dict[str, object],
    *,
    tokenizer,
    chat_template: str,
    text_mode: str,
    strip_source_excerpt: bool,
    system_prompt: str,
) -> Dict[str, str]:
    base = _base_record(example)
    if "text" in base and isinstance(base["text"], str):
        text = base["text"].strip()
        if strip_source_excerpt:
            text = _strip_source_excerpt(text)
        if not text:
            return {"text": ""}
        if text_mode == "raw":
            return {"text": text}
        prompt = f"<s>[INST]\n{system_prompt}\n\n{text}\n[/INST]"
        return {"text": prompt}

    instruction = str(base.get("instruction") or "").strip()
    user_input = str(base.get("input") or "").strip()
    output = str(base.get("output") or "").strip()
    if not instruction:
        return {"text": ""}

    if (
        chat_template != "off"
        and tokenizer is not None
        and hasattr(tokenizer, "apply_chat_template")
    ):
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        user_parts = [instruction, user_input]
        user_text = "\n\n".join([part for part in user_parts if part])
        if user_text:
            messages.append({"role": "user", "content": user_text})
        if output:
            messages.append({"role": "assistant", "content": output})
        try:
            rendered = tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=False,
            )
            return {"text": rendered}
        except Exception:
            pass

    prompt = f"<s>[INST]\n{instruction}"
    if user_input:
        prompt = f"{prompt}\n\n{user_input}"
    prompt = f"{prompt}\n[/INST]"
    if output:
        prompt = f"{prompt}{output}"
    return {"text": prompt}

_DIFFICULTY_RANKS = {
    "beginner": 1,
    "easy": 1,
    "basic": 1,
    "intro": 1,
    "introductory": 1,
    "intermediate": 2,
    "medium": 2,
    "mid": 2,
    "advanced": 3,
    "hard": 3,
    "expert": 4,
    "master": 5,
    "expert-level": 4,
}


def _normalize_topic(value: object) -> str:
    text = str(value or "").strip().lower()
    return text if text else "zzzz"


def _difficulty_rank(value: object, *, order: str) -> int:
    if value is None:
        return 999
    text = str(value).strip().lower()
    rank = None
    if text.isdigit():
        rank = int(text)
    else:
        match = re.search(r"\d+", text)
        if match:
            rank = int(match.group(0))
        else:
            rank = _DIFFICULTY_RANKS.get(text)
    if rank is None:
        rank = 999
    else:
        rank = max(1, min(5, rank))
    if order == "hard-first" and rank != 999:
        return -rank
    return rank


def _rkc_rank(example: Dict[str, object], *, order: str) -> int:
    level = example.get("curriculum_level")
    if level is None:
        rkc_payload = example.get("rkc")
        if isinstance(rkc_payload, dict):
            level = rkc_payload.get("curriculum_level")
    try:
        rank = int(level)
    except (TypeError, ValueError):
        rank = 999
    else:
        rank = max(1, min(5, rank))
    if order == "hard-first" and rank != 999:
        return -rank
    return rank


def _apply_curriculum_sort(dataset, *, mode: str, difficulty_order: str):
    if mode == "off":
        return dataset

    def _add_keys(example: Dict[str, object], idx: int) -> Dict[str, object]:
        return {
            "curriculum_topic": _normalize_topic(example.get("topic")),
            "curriculum_difficulty": _difficulty_rank(
                example.get("difficulty"), order=difficulty_order
            ),
            "curriculum_rkc": _rkc_rank(example, order=difficulty_order),
            "curriculum_index": idx,
        }

    dataset = dataset.map(_add_keys, with_indices=True)
    if mode == "difficulty":
        sort_keys = ["curriculum_difficulty", "curriculum_index"]
    elif mode == "topic":
        sort_keys = ["curriculum_topic", "curriculum_index"]
    elif mode == "topic-difficulty":
        sort_keys = ["curriculum_topic", "curriculum_difficulty", "curriculum_index"]
    elif mode == "rkc":
        sort_keys = ["curriculum_rkc", "curriculum_index"]
    else:
        return dataset
    return dataset.sort(sort_keys)


def _resolve_precision(precision: str, *, gpu_available: bool) -> Dict[str, bool]:
    if precision == "fp16":
        return {"fp16": True, "bf16": False}
    if precision == "bf16":
        return {"fp16": False, "bf16": True}
    if precision == "fp32":
        return {"fp16": False, "bf16": False}
    if precision == "auto" and gpu_available:
        return {"fp16": True, "bf16": False}
    return {"fp16": False, "bf16": False}


def _supports_attn_impl(fn) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    for param in params.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return True
    return "attn_implementation" in params


def _configure_sdpa_kernel(choice: str) -> Optional[str]:
    if choice == "auto":
        return None
    try:
        import torch
    except ImportError:
        return "torch missing"
    if not hasattr(torch.backends, "cuda"):
        return "cuda backend unavailable"
    enable_flash = choice == "flash"
    enable_math = choice == "math"
    enable_mem = choice == "mem_efficient"
    if hasattr(torch.backends.cuda, "enable_flash_sdp"):
        torch.backends.cuda.enable_flash_sdp(enable_flash)
        torch.backends.cuda.enable_math_sdp(enable_math)
        torch.backends.cuda.enable_mem_efficient_sdp(enable_mem)
        return None
    # Calling the legacy context-manager factory without entering it does not
    # change global state.  Surface that limitation rather than reporting a
    # successful override which never took effect.
    if hasattr(torch.backends.cuda, "sdp_kernel"):
        return "only context-manager SDPA controls are available"
    return "sdpa kernel controls unavailable"


def main() -> int:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"[TransformersTrain] Missing dataset: {dataset_path}", file=sys.stderr)
        return 1
    output_dir = Path(args.output_dir)
    deps_ok = _deps_available()

    if args.dry_run:
        status = "dry_run_ok" if deps_ok else "dry_run_missing_deps"
        payload = {
            "model_id": args.model_id,
            "dataset_path": str(dataset_path),
            "status": status,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        _write_meta(output_dir, payload, name="train_transformers_stub.json")
        return 0

    if not deps_ok:
        _run_stub(dataset_path, output_dir, args.model_id, "missing_dependencies")
        return 0

    import torch
    import datasets
    import transformers
    from datasets import load_dataset
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        DataCollatorForLanguageModeling,
        Trainer,
        TrainingArguments,
    )

    if not torch.cuda.is_available():
        if not args.allow_cpu:
            print(
                "[TransformersTrain] GPU not available. Use --allow-cpu to attempt CPU fallback.",
                file=sys.stderr,
            )
            return 1
        print(
            "[TransformersTrain] WARNING: GPU not available; attempting CPU fallback.",
            file=sys.stderr,
        )

    _apply_determinism(args.determinism, args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    if args.determinism != "off":
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
        try:
            if args.determinism == "soft":
                torch.use_deterministic_algorithms(True, warn_only=True)
            else:
                torch.use_deterministic_algorithms(True)
        except TypeError:
            torch.use_deterministic_algorithms(True)
        if hasattr(torch.backends.cuda.matmul, "allow_tf32"):
            torch.backends.cuda.matmul.allow_tf32 = False
        if hasattr(torch.backends.cudnn, "allow_tf32"):
            torch.backends.cudnn.allow_tf32 = False

    sdpa_warning = _configure_sdpa_kernel(args.sdpa_kernel)
    if sdpa_warning:
        print(f"[TransformersTrain] SDPA kernel override skipped: {sdpa_warning}", file=sys.stderr)

    local_files_only = not args.allow_download
    tokenizer = AutoTokenizer.from_pretrained(
        args.model_id,
        local_files_only=local_files_only,
        use_fast=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token or tokenizer.unk_token
    model_kwargs = {"local_files_only": local_files_only}
    pending_attn_impl = None
    attn_impl = args.attn_implementation if args.attn_implementation != "auto" else None
    if attn_impl:
        if _supports_attn_impl(AutoModelForCausalLM.from_pretrained):
            model_kwargs["attn_implementation"] = attn_impl
        else:
            pending_attn_impl = attn_impl
    try:
        model = AutoModelForCausalLM.from_pretrained(args.model_id, **model_kwargs)
    except Exception as exc:
        if "attn_implementation" in model_kwargs:
            print(
                f"[TransformersTrain] attn_implementation '{attn_impl}' unsupported; retrying default.",
                file=sys.stderr,
            )
            model_kwargs.pop("attn_implementation", None)
            try:
                model = AutoModelForCausalLM.from_pretrained(args.model_id, **model_kwargs)
            except Exception as retry_exc:
                if _is_cuda_oom(retry_exc):
                    _report_cuda_oom(output_dir, args.model_id, retry_exc)
                    return 1
                raise
        else:
            if _is_cuda_oom(exc):
                _report_cuda_oom(output_dir, args.model_id, exc)
                return 1
            raise exc
    if pending_attn_impl and hasattr(model, "config"):
        model.config.attn_implementation = pending_attn_impl
        print(
            f"[TransformersTrain] attn_implementation '{pending_attn_impl}' set on config.",
            file=sys.stderr,
        )
    if args.enable_xformers:
        try:
            model.enable_xformers_memory_efficient_attention()
            print("[TransformersTrain] xFormers attention enabled.", file=sys.stderr)
        except Exception as exc:
            print(f"[TransformersTrain] xFormers enable failed: {exc}", file=sys.stderr)

    dataset_hash = _hash_file(dataset_path)
    dataset = load_dataset("json", data_files=str(dataset_path), split="train")
    raw_records = len(dataset)
    decision_dropped = 0
    if "decision" in dataset.column_names:
        before = len(dataset)
        dataset = dataset.filter(
            lambda x: (x.get("decision") or "keep") in {"keep", "revise"}
        )
        decision_dropped = before - len(dataset)
    quality_status_dropped = 0
    if "quality_status" in dataset.column_names:
        before = len(dataset)
        dataset = dataset.filter(
            lambda x: x.get("quality_status") == "accepted"
            and x.get("provenance_status", "verified") != "review"
        )
        quality_status_dropped = before - len(dataset)
    if args.curriculum_mode in {"difficulty", "topic-difficulty"} and "difficulty" not in dataset.column_names:
        print(
            "[TransformersTrain] Curriculum uses difficulty, but dataset has no difficulty field.",
            file=sys.stderr,
        )
    if args.curriculum_mode in {"topic", "topic-difficulty"} and "topic" not in dataset.column_names:
        print(
            "[TransformersTrain] Curriculum uses topic, but dataset has no topic field.",
            file=sys.stderr,
        )
    if args.curriculum_mode == "rkc" and not {
        "curriculum_level",
        "rkc",
    }.intersection(dataset.column_names):
        print(
            "[TransformersTrain] Curriculum uses RKC, but dataset has no curriculum_level or rkc field.",
            file=sys.stderr,
        )
    dataset = _apply_curriculum_sort(
        dataset,
        mode=args.curriculum_mode,
        difficulty_order=args.curriculum_difficulty_order,
    )
    drop_columns = list(dataset.column_names)
    dataset = dataset.map(
        _format_record,
        remove_columns=drop_columns,
        fn_kwargs={
            "tokenizer": tokenizer,
            "chat_template": args.chat_template,
            "text_mode": args.text_mode,
            "strip_source_excerpt": args.strip_source_excerpt,
            "system_prompt": args.system_prompt,
        },
    )
    dataset = dataset.filter(lambda x: bool(x.get("text", "").strip()))
    min_text_chars_dropped = 0
    if args.min_text_chars > 0:
        before = len(dataset)
        dataset = dataset.filter(
            lambda x: len(x.get("text", "")) >= args.min_text_chars
        )
        after = len(dataset)
        if after != before:
            print(
                f"[TransformersTrain] Min text chars filter: {before} -> {after}",
                file=sys.stderr,
            )
        min_text_chars_dropped = before - after
    dedup_dropped = 0
    if args.dedup_text:
        before = len(dataset)
        seen: Set[str] = set()

        def _dedup(example: Dict[str, str]) -> bool:
            text = example.get("text", "")
            if not text:
                return False
            digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
            if digest in seen:
                return False
            seen.add(digest)
            return True

        dataset = dataset.filter(_dedup)
        after = len(dataset)
        if after != before:
            print(
                f"[TransformersTrain] Deduplicated text records: {before} -> {after}",
                file=sys.stderr,
            )
        dedup_dropped = before - after
    if args.max_samples and len(dataset) > args.max_samples:
        dataset = dataset.select(range(args.max_samples))
    final_records = len(dataset)

    def _tokenize(batch: Dict[str, list]) -> Dict[str, list]:
        encoded = tokenizer(
            batch["text"],
            truncation=True,
            max_length=args.max_seq_length,
        )
        encoded["labels"] = [list(seq) for seq in encoded["input_ids"]]
        return encoded

    dataset = dataset.map(_tokenize, batched=True, remove_columns=["text"])
    if len(dataset) == 0:
        print("[TransformersTrain] No usable records after preprocessing.", file=sys.stderr)
        return 1

    precision_flags = _resolve_precision(
        args.precision,
        gpu_available=torch.cuda.is_available(),
    )
    group_by_length = args.group_by_length
    if group_by_length and args.curriculum_mode != "off":
        print(
            "[TransformersTrain] group-by-length disabled (curriculum active).",
            file=sys.stderr,
        )
        group_by_length = False
    dataloader_num_workers = args.dataloader_num_workers
    dataloader_pin_memory = args.dataloader_pin_memory
    dataloader_persistent_workers = args.dataloader_persistent_workers
    if args.determinism != "off":
        if dataloader_num_workers is None:
            dataloader_num_workers = 0
        if dataloader_pin_memory is None:
            dataloader_pin_memory = False
        if dataloader_persistent_workers is None:
            dataloader_persistent_workers = False
    training_args_kwargs = {
        "output_dir": str(output_dir),
        "per_device_train_batch_size": args.batch_size,
        "gradient_accumulation_steps": args.grad_accum,
        "learning_rate": args.learning_rate,
        "num_train_epochs": args.epochs,
        "max_steps": args.max_steps if args.max_steps > 0 else -1,
        "logging_steps": args.logging_steps,
        "save_steps": args.save_steps,
        "save_total_limit": args.save_total_limit,
        "fp16": precision_flags["fp16"],
        "bf16": precision_flags["bf16"],
        "report_to": "none",
        "seed": args.seed,
        "data_seed": args.seed,
        "group_by_length": group_by_length,
    }
    if dataloader_num_workers is not None:
        training_args_kwargs["dataloader_num_workers"] = dataloader_num_workers
    if dataloader_pin_memory is not None:
        training_args_kwargs["dataloader_pin_memory"] = dataloader_pin_memory
    if dataloader_persistent_workers is not None:
        training_args_kwargs["dataloader_persistent_workers"] = dataloader_persistent_workers

    training_args = TrainingArguments(**training_args_kwargs)

    data_collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)

    shuffle = args.shuffle
    if shuffle is None:
        shuffle = args.curriculum_mode == "off"
        if args.determinism != "off":
            shuffle = False
    if args.curriculum_mode != "off":
        print(
            f"[TransformersTrain] Curriculum mode: {args.curriculum_mode} "
            f"(difficulty order: {args.curriculum_difficulty_order})",
            file=sys.stderr,
        )
    print(f"[TransformersTrain] Shuffle: {shuffle}", file=sys.stderr)

    if not shuffle:
        from torch.utils.data import SequentialSampler
        from transformers.trainer_utils import has_length

        class _SequentialTrainer(Trainer):
            def _get_train_sampler(self):
                if self.train_dataset is None or not has_length(self.train_dataset):
                    return None
                return SequentialSampler(self.train_dataset)

        trainer_cls = _SequentialTrainer
    else:
        trainer_cls = Trainer

    trainer = trainer_cls(
        model=model,
        args=training_args,
        train_dataset=dataset,
        data_collator=data_collator,
        tokenizer=tokenizer,
    )

    try:
        trainer.train()
        trainer.save_model(str(output_dir))
    except Exception as exc:
        if _is_cuda_oom(exc):
            _report_cuda_oom(output_dir, args.model_id, exc)
            return 1
        raise
    tokenizer.save_pretrained(str(output_dir))

    versions = {
        "python": sys.version.split()[0],
        "torch": getattr(torch, "__version__", "unknown"),
        "transformers": getattr(transformers, "__version__", "unknown"),
        "datasets": getattr(datasets, "__version__", "unknown"),
    }
    payload = {
        "model_id": args.model_id,
        "dataset_path": str(dataset_path),
        "dataset_sha256": dataset_hash,
        "status": "trained",
        "engine": "transformers",
        "output_dir": str(output_dir),
        "records": final_records,
        "records_raw": raw_records,
        "records_decision_dropped": decision_dropped,
        "records_quality_status_dropped": quality_status_dropped,
        "records_min_text_chars_dropped": min_text_chars_dropped,
        "records_dedup_dropped": dedup_dropped,
        "precision": args.precision,
        "determinism": args.determinism,
        "attn_implementation": args.attn_implementation,
        "sdpa_kernel": args.sdpa_kernel,
        "enable_xformers": args.enable_xformers,
        "min_text_chars": args.min_text_chars,
        "dedup_text": args.dedup_text,
        "group_by_length": group_by_length,
        "curriculum_mode": args.curriculum_mode,
        "curriculum_difficulty_order": args.curriculum_difficulty_order,
        "shuffle": shuffle,
        "seed": args.seed,
        "max_samples": args.max_samples,
        "dataloader_num_workers": dataloader_num_workers,
        "dataloader_pin_memory": dataloader_pin_memory,
        "dataloader_persistent_workers": dataloader_persistent_workers,
        "versions": versions,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_meta(output_dir, payload, name="train_transformers.json")
    print("[TransformersTrain] Training complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
