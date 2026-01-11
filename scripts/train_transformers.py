#!/usr/bin/env python3
"""
Minimal transformers backend wiring.
Runs a basic causal LM fine-tune when dependencies are available.
Falls back to stub metadata for missing dependencies or dry runs.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict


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
        "--max-samples",
        type=int,
        default=0,
        help="Limit dataset records (0 = all)",
    )
    return parser.parse_args()


def _write_meta(output_dir: Path, payload: Dict[str, object], *, name: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    meta_path = output_dir / name
    meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    print(f"[TransformersTrain] Wrote metadata: {meta_path}")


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


def _format_record(example: Dict[str, object]) -> Dict[str, str]:
    if "instruction" in example:
        instruction = str(example.get("instruction") or "").strip()
        user_input = str(example.get("input") or "").strip()
        output = str(example.get("output") or "").strip()
        if not instruction:
            return {"text": ""}
        prompt = f"<s>[INST]\n{instruction}"
        if user_input:
            prompt = f"{prompt}\n\n{user_input}"
        prompt = f"{prompt}\n[/INST]"
        if output:
            prompt = f"{prompt}{output}"
        return {"text": prompt}

    text = str(example.get("text") or "").strip()
    if not text:
        return {"text": ""}
    prompt = f"<s>[INST]\nYou are a precise, technical AI assistant.\n\n{text}\n[/INST]"
    return {"text": prompt}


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

    local_files_only = not args.allow_download
    tokenizer = AutoTokenizer.from_pretrained(
        args.model_id,
        local_files_only=local_files_only,
        use_fast=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token or tokenizer.unk_token
    model = AutoModelForCausalLM.from_pretrained(
        args.model_id,
        local_files_only=local_files_only,
    )

    dataset = load_dataset("json", data_files=str(dataset_path), split="train")
    if "decision" in dataset.column_names:
        dataset = dataset.filter(lambda x: x.get("decision", "keep") == "keep")
    dataset = dataset.map(_format_record, remove_columns=dataset.column_names)
    dataset = dataset.filter(lambda x: bool(x.get("text", "").strip()))
    if args.max_samples and len(dataset) > args.max_samples:
        dataset = dataset.select(range(args.max_samples))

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
    training_args = TrainingArguments(
        output_dir=str(output_dir),
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.learning_rate,
        num_train_epochs=args.epochs,
        max_steps=args.max_steps if args.max_steps > 0 else -1,
        logging_steps=args.logging_steps,
        save_steps=args.save_steps,
        save_total_limit=args.save_total_limit,
        fp16=precision_flags["fp16"],
        bf16=precision_flags["bf16"],
        report_to="none",
    )

    data_collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=dataset,
        data_collator=data_collator,
        tokenizer=tokenizer,
    )

    trainer.train()
    trainer.save_model(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))

    payload = {
        "model_id": args.model_id,
        "dataset_path": str(dataset_path),
        "status": "trained",
        "engine": "transformers",
        "output_dir": str(output_dir),
        "records": len(dataset),
        "precision": args.precision,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_meta(output_dir, payload, name="train_transformers.json")
    print("[TransformersTrain] Training complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
