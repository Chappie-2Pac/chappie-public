#!/usr/bin/env python3
"""
Parameterizable Unsloth training helper.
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
from pathlib import Path
from typing import Set

if "UNSLOTH_IS_PRESENT" not in os.environ:
    os.environ["UNSLOTH_IS_PRESENT"] = "1"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train a model with Unsloth")
    parser.add_argument(
        "--model-id",
        default="mistralai/Mistral-7B-Instruct-v0.3",
        help="Model id or local path",
    )
    parser.add_argument(
        "--dataset",
        default="training_ready_units.jsonl",
        help="JSONL dataset path",
    )
    parser.add_argument(
        "--output-dir",
        default="storage/models/llm_custom",
        help="Output directory for trained weights",
    )
    parser.add_argument(
        "--max-seq-length",
        type=int,
        default=1024,
        help="Max sequence length",
    )
    parser.add_argument(
        "--load-in-4bit",
        dest="load_in_4bit",
        action="store_true",
        help="Load model in 4-bit (default)",
    )
    parser.add_argument(
        "--no-load-in-4bit",
        dest="load_in_4bit",
        action="store_false",
        help="Disable 4-bit loading",
    )
    parser.set_defaults(load_in_4bit=True)
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1,
        help="Per-device batch size",
    )
    parser.add_argument(
        "--grad-accum",
        type=int,
        default=16,
        help="Gradient accumulation steps",
    )
    parser.add_argument(
        "--epochs",
        type=int,
        default=3,
        help="Training epochs",
    )
    parser.add_argument(
        "--learning-rate",
        type=float,
        default=2e-4,
        help="Learning rate",
    )
    parser.add_argument(
        "--determinism",
        choices=["off", "soft", "hard"],
        default="off",
        help="Determinism mode (off, soft=warn, hard=error).",
    )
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
    parser.add_argument(
        "--packing",
        action="store_true",
        help="Enable packing",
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
        "--allow-cpu",
        action="store_true",
        help="Allow CPU fallback when GPU is unavailable",
    )
    parser.add_argument(
        "--allow-download",
        action="store_true",
        help="Allow model downloads (default: require local model path).",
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
    return parser.parse_args()


def _strip_source_excerpt(text: str) -> str:
    marker = "Source excerpt:"
    idx = text.find(marker)
    if idx == -1:
        return text
    return text[:idx].rstrip()


def _supports_attn_impl(fn) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    for param in params.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            return True
    return "attn_implementation" in params


def _configure_sdpa_kernel(choice: str) -> str | None:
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
    # Older PyTorch releases expose only the context-manager API.  Calling
    # that function without entering the context is a silent no-op, so report
    # the limitation instead of claiming that the override was applied.
    if hasattr(torch.backends.cuda, "sdp_kernel"):
        return "only context-manager SDPA controls are available"
    return "sdpa kernel controls unavailable"


def _apply_determinism(mode: str, seed: int) -> None:
    if mode == "off":
        return
    os.environ.setdefault("PYTHONHASHSEED", str(seed))
    if os.environ.get("PYTHONHASHSEED") != str(seed):
        print(
            "[Train] WARNING: PYTHONHASHSEED must be set at process start for full determinism.",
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


def _write_meta(output_dir: Path, payload: dict, *, name: str) -> None:
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    meta_path = Path(output_dir) / name
    meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[Train] Wrote metadata: {meta_path}", file=sys.stderr)


def _portable_model_reference(model_id: str, repo_root: Path) -> str:
    """Return a stable repository-relative reference for local project models."""

    candidate = Path(str(model_id)).expanduser()
    if not candidate.is_absolute():
        return str(model_id)
    try:
        return candidate.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return str(model_id)


def _rewrite_adapter_model_reference(output_dir: Path, model_id: str, repo_root: Path) -> str:
    """Make PEFT's adapter config portable after Unsloth writes it.

    PEFT records the resolved absolute model path.  That path commonly came
    from a different checkout after a project move, making an otherwise valid
    adapter unloadable.  Repository-local models can be represented relative
    to the project root; external/downloaded model ids remain unchanged.
    """

    portable = _portable_model_reference(model_id, repo_root)
    config_path = Path(output_dir) / "adapter_config.json"
    if config_path.is_file() and portable != model_id:
        try:
            payload = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and payload.get("base_model_name_or_path"):
                payload["base_model_name_or_path"] = portable
                config_path.write_text(
                    json.dumps(payload, ensure_ascii=True, indent=2) + "\n",
                    encoding="utf-8",
                )
        except (OSError, json.JSONDecodeError):
            # The trained artifact itself is still useful; metadata reports
            # the resolved path so the packaging problem remains diagnosable.
            pass
    return portable


def _hash_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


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


def _rkc_rank(example: dict, *, order: str) -> int:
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

    def _add_keys(example: dict, idx: int) -> dict:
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


def _base_record(example: dict) -> dict:
    if "instruction" in example:
        instruction = (example.get("instruction") or "").strip()
        user_input = (example.get("input") or "").strip()
        output = (example.get("output") or "").strip()

        if not instruction:
            return {"text": ""}

        return {
            "instruction": instruction,
            "input": user_input,
            "output": output,
        }

    text = (example.get("text") or "").strip()
    if not text:
        return {"text": ""}
    return {"text": text}


def _format_record(
    example: dict,
    *,
    tokenizer,
    chat_template: str,
    text_mode: str,
    strip_source_excerpt: bool,
    system_prompt: str,
) -> dict:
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

    instruction = (base.get("instruction") or "").strip()
    user_input = (base.get("input") or "").strip()
    output = (base.get("output") or "").strip()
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


def main() -> None:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"[Train] Missing dataset: {dataset_path}", file=sys.stderr)
        raise SystemExit(1)

    model_id = args.model_id
    model_path = Path(model_id).expanduser()
    if not model_path.is_absolute():
        repo_root = Path(__file__).resolve().parent.parent
        candidate = (repo_root / model_path).resolve()
        if candidate.exists():
            model_path = candidate
    if model_path.exists():
        model_id = str(model_path)
    elif not args.allow_download:
        print(
            "[Train] Model not found locally. Provide a local path or pass --allow-download.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    try:
        import torch
        import unsloth as unsloth_module
        import datasets as datasets_module
        import transformers as transformers_module
        import trl as trl_module
        from datasets import load_dataset
        from unsloth import FastLanguageModel
        from trl import SFTConfig, SFTTrainer
    except ImportError as exc:
        print(
            "[Train] Missing training dependencies. Install unsloth, datasets, trl, transformers.",
            file=sys.stderr,
        )
        print(f"[Train] Import error: {exc}", file=sys.stderr)
        raise SystemExit(1)

    if not torch.cuda.is_available():
        if not args.allow_cpu:
            print(
                "[Train] GPU not available. Use --allow-cpu to attempt CPU fallback.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        print(
            "[Train] WARNING: GPU not available; attempting CPU fallback.",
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
        print(f"[Train] SDPA kernel override skipped: {sdpa_warning}", file=sys.stderr)

    kwargs = {
        "model_name": model_id,
        "max_seq_length": args.max_seq_length,
        "load_in_4bit": args.load_in_4bit,
        "dtype": None,
    }
    pending_attn_impl = None
    attn_impl = args.attn_implementation if args.attn_implementation != "auto" else None
    if attn_impl:
        if _supports_attn_impl(FastLanguageModel.from_pretrained):
            kwargs["attn_implementation"] = attn_impl
        else:
            pending_attn_impl = attn_impl
    if not args.allow_download:
        try:
            signature = inspect.signature(FastLanguageModel.from_pretrained)
            params = signature.parameters
            supports_kwargs = any(
                param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
            )
            if supports_kwargs or "local_files_only" in params:
                kwargs["local_files_only"] = True
        except (TypeError, ValueError):
            pass
    try:
        model, tokenizer = FastLanguageModel.from_pretrained(**kwargs)
    except Exception as exc:
        if "attn_implementation" in kwargs:
            print(
                f"[Train] attn_implementation '{attn_impl}' unsupported; retrying default.",
                file=sys.stderr,
            )
            kwargs.pop("attn_implementation", None)
            model, tokenizer = FastLanguageModel.from_pretrained(**kwargs)
        else:
            raise exc
    if pending_attn_impl and hasattr(model, "config"):
        model.config.attn_implementation = pending_attn_impl
        print(
            f"[Train] attn_implementation '{pending_attn_impl}' set on config.",
            file=sys.stderr,
        )
    if args.enable_xformers:
        try:
            model.enable_xformers_memory_efficient_attention()
            print("[Train] xFormers attention enabled.", file=sys.stderr)
        except Exception as exc:
            print(f"[Train] xFormers enable failed: {exc}", file=sys.stderr)

    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        lora_alpha=16,
        lora_dropout=0.05,
        target_modules=[
            "q_proj",
            "k_proj",
            "v_proj",
            "o_proj",
            "gate_proj",
            "up_proj",
            "down_proj",
        ],
        use_gradient_checkpointing=True,
    )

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
            "[Train] Curriculum uses difficulty, but dataset has no difficulty field.",
            file=sys.stderr,
        )
    if args.curriculum_mode in {"topic", "topic-difficulty"} and "topic" not in dataset.column_names:
        print(
            "[Train] Curriculum uses topic, but dataset has no topic field.",
            file=sys.stderr,
        )
    if args.curriculum_mode == "rkc" and not {
        "curriculum_level",
        "rkc",
    }.intersection(dataset.column_names):
        print(
            "[Train] Curriculum uses RKC, but dataset has no curriculum_level or rkc field.",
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
        dataset = dataset.filter(lambda x: len(x.get("text", "")) >= args.min_text_chars)
        after = len(dataset)
        if after != before:
            print(f"[Train] Min text chars filter: {before} -> {after}", file=sys.stderr)
        min_text_chars_dropped = before - after
    dedup_dropped = 0
    if args.dedup_text:
        before = len(dataset)
        seen: Set[str] = set()

        def _dedup(example: dict) -> bool:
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
            print(f"[Train] Deduplicated text records: {before} -> {after}", file=sys.stderr)
        dedup_dropped = before - after
    if len(dataset) == 0:
        print("[Train] No usable records after preprocessing.", file=sys.stderr)
        raise SystemExit(1)

    shuffle = args.shuffle
    if shuffle is None:
        shuffle = args.curriculum_mode == "off"
        if args.determinism != "off":
            shuffle = False
    if args.curriculum_mode != "off":
        print(
            f"[Train] Curriculum mode: {args.curriculum_mode} "
            f"(difficulty order: {args.curriculum_difficulty_order})",
            file=sys.stderr,
        )
    print(f"[Train] Shuffle: {shuffle}", file=sys.stderr)

    if not shuffle:
        from torch.utils.data import SequentialSampler

        class _SequentialSFTTrainer(SFTTrainer):
            def _get_train_sampler(self, train_dataset=None):
                if train_dataset is None:
                    train_dataset = self.train_dataset
                if train_dataset is None:
                    return None
                try:
                    len(train_dataset)
                except TypeError:
                    return None
                return SequentialSampler(train_dataset)

        trainer_cls = _SequentialSFTTrainer
    else:
        trainer_cls = SFTTrainer

    group_by_length = args.group_by_length
    if group_by_length and args.curriculum_mode != "off":
        print("[Train] group-by-length disabled (curriculum active).", file=sys.stderr)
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

    sft_kwargs = {
        "output_dir": args.output_dir,
        "per_device_train_batch_size": args.batch_size,
        "gradient_accumulation_steps": args.grad_accum,
        "learning_rate": args.learning_rate,
        "num_train_epochs": args.epochs,
        "logging_steps": 10,
        "save_steps": 250,
        "save_total_limit": 2,
        "fp16": False,
        "bf16": False,
        "optim": "adamw_8bit",
        "report_to": "none",
        "dataset_text_field": "text",
        "max_length": args.max_seq_length,
        "packing": args.packing,
        "seed": args.seed,
        "data_seed": args.seed,
    }
    for key, value in (
        ("dataloader_num_workers", dataloader_num_workers),
        ("dataloader_pin_memory", dataloader_pin_memory),
        ("dataloader_persistent_workers", dataloader_persistent_workers),
    ):
        if value is None:
            continue
        try:
            if key in inspect.signature(SFTConfig).parameters:
                sft_kwargs[key] = value
            else:
                print(f"[Train] {key} unsupported by this TRL version.", file=sys.stderr)
        except (TypeError, ValueError):
            print(f"[Train] {key} unsupported by this TRL version.", file=sys.stderr)
    if group_by_length:
        try:
            if "group_by_length" in inspect.signature(SFTConfig).parameters:
                sft_kwargs["group_by_length"] = True
            else:
                print("[Train] group-by-length unsupported by this TRL version.", file=sys.stderr)
        except (TypeError, ValueError):
            print("[Train] group-by-length unsupported by this TRL version.", file=sys.stderr)

    sft_config = SFTConfig(**sft_kwargs)

    trainer = trainer_cls(
        model=model,
        args=sft_config,
        train_dataset=dataset,
        processing_class=tokenizer,
    )

    trainer.train()
    model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)
    repo_root = Path(__file__).resolve().parent.parent
    portable_model_id = _rewrite_adapter_model_reference(
        Path(args.output_dir), model_id, repo_root
    )

    versions = {
        "python": sys.version.split()[0],
        "torch": getattr(torch, "__version__", "unknown"),
        "transformers": getattr(transformers_module, "__version__", "unknown"),
        "trl": getattr(trl_module, "__version__", "unknown"),
        "unsloth": getattr(unsloth_module, "__version__", "unknown"),
        "datasets": getattr(datasets_module, "__version__", "unknown"),
    }
    payload = {
        "model_id": portable_model_id,
        "model_id_resolved": model_id,
        "dataset_path": str(dataset_path),
        "dataset_sha256": dataset_hash,
        "status": "trained",
        "engine": "unsloth",
        "output_dir": str(args.output_dir),
        "records": len(dataset),
        "records_raw": raw_records,
        "records_decision_dropped": decision_dropped,
        "records_quality_status_dropped": quality_status_dropped,
        "records_min_text_chars_dropped": min_text_chars_dropped,
        "records_dedup_dropped": dedup_dropped,
        "max_seq_length": args.max_seq_length,
        "batch_size": args.batch_size,
        "grad_accum": args.grad_accum,
        "epochs": args.epochs,
        "learning_rate": args.learning_rate,
        "load_in_4bit": args.load_in_4bit,
        "packing": args.packing,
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
        "dataloader_num_workers": dataloader_num_workers,
        "dataloader_pin_memory": dataloader_pin_memory,
        "dataloader_persistent_workers": dataloader_persistent_workers,
        "versions": versions,
    }
    _write_meta(Path(args.output_dir), payload, name="train_unsloth.json")
    print("[Train] Training complete.")


if __name__ == "__main__":
    main()
