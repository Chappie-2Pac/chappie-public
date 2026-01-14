#!/usr/bin/env python3
"""
Parameterizable Unsloth training helper.
"""

from __future__ import annotations

import argparse
import inspect
import sys
from pathlib import Path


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
        "--packing",
        action="store_true",
        help="Enable packing",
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
    return parser.parse_args()


def _format_record(example: dict) -> dict:
    if "instruction" in example:
        instruction = (example.get("instruction") or "").strip()
        user_input = (example.get("input") or "").strip()
        output = (example.get("output") or "").strip()

        if not instruction:
            return {"text": ""}

        prompt = f"<s>[INST]\n{instruction}"
        if user_input:
            prompt = f"{prompt}\n\n{user_input}"
        prompt = f"{prompt}\n[/INST]"
        if output:
            prompt = f"{prompt}{output}"
        return {"text": prompt}

    text = (example.get("text") or "").strip()
    if not text:
        return {"text": ""}
    prompt = f"<s>[INST]\nYou are a precise, technical AI assistant.\n\n{text}\n[/INST]"
    return {"text": prompt}


def main() -> None:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        print(f"[Train] Missing dataset: {dataset_path}", file=sys.stderr)
        raise SystemExit(1)

    model_id = args.model_id
    model_path = Path(model_id).expanduser()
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

    kwargs = {
        "model_name": model_id,
        "max_seq_length": args.max_seq_length,
        "load_in_4bit": args.load_in_4bit,
        "dtype": None,
    }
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
    model, tokenizer = FastLanguageModel.from_pretrained(**kwargs)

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

    dataset = load_dataset("json", data_files=str(dataset_path), split="train")
    if "decision" in dataset.column_names:
        dataset = dataset.filter(lambda x: x.get("decision", "keep") == "keep")

    dataset = dataset.map(_format_record)
    dataset = dataset.filter(lambda x: bool(x.get("text", "").strip()))

    processed = []
    for example in dataset:
        text = (example.get("text") or "").strip()
        if not text:
            continue
        tokenized = tokenizer(text, add_special_tokens=True)
        processed.append(
            {
                "input_ids": tokenized["input_ids"],
                "attention_mask": tokenized.get("attention_mask"),
            }
        )
    if not processed:
        print("[Train] No usable records after preprocessing.", file=sys.stderr)
        raise SystemExit(1)
    from datasets import Dataset

    dataset = Dataset.from_list(processed)

    sft_config = SFTConfig(
        output_dir=args.output_dir,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.learning_rate,
        num_train_epochs=args.epochs,
        logging_steps=10,
        save_steps=250,
        save_total_limit=2,
        fp16=False,
        bf16=False,
        optim="adamw_8bit",
        report_to="none",
        dataset_text_field="text",
        max_length=args.max_seq_length,
        packing=args.packing,
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_config,
        train_dataset=dataset,
        processing_class=tokenizer,
    )

    trainer.train()
    model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)

    print("[Train] Training complete.")


if __name__ == "__main__":
    main()
