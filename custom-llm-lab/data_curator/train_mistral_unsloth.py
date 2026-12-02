#!/usr/bin/env python3
"""Compatibility entrypoint for Chappie's canonical Unsloth trainer.

This file is kept for older data-curator commands. The implementation lives
in :mod:`scripts.train_unsloth`; keeping one training implementation avoids
drift between the legacy and the supported Chappie paths.

Importing this module is intentionally dependency-free. In particular, it
does not import Unsloth, Transformers, PyTorch, or Datasets and it never loads
or downloads a model until the delegated trainer is explicitly started.

The legacy aliases ``--model-name`` and ``--data-path`` are translated to the
canonical ``--model-id`` and ``--dataset`` options. A model download is never
enabled implicitly: pass ``--allow-download`` when a remote model is intended.
For reproducible local runs, the wrapper prefers Chappie's repository-local
Mistral v0.3 snapshot when it is present.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Iterable, Sequence


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCAL_MODEL = Path("storage/models/mistralai__Mistral-7B-Instruct-v0.3")
DEFAULT_MODEL_ID = "mistralai/Mistral-7B-Instruct-v0.3"
DEFAULT_DATASET = Path("custom-llm-lab/data_curator/training_ready_units.jsonl")
DEFAULT_OUTPUT_DIR = Path("storage/models/mistral-7b-custom")

# These names existed in the original script. Keep them as configuration
# references for callers that imported them, but do not use them to load any
# optional dependency or model at module import time.
MODEL_NAME = DEFAULT_MODEL_ID
DATA_PATH = str(DEFAULT_DATASET)
OUTPUT_DIR = str(DEFAULT_OUTPUT_DIR)
MAX_SEQ_LENGTH = 1024
LOAD_IN_4BIT = True


def _configured_model_id() -> str:
    """Return the explicit environment override or the best local default.

    ``CHAPPIE_UNSLOTH_MODEL_ID`` may be either a local path or a Hugging Face
    model id. If no override is provided, an existing local project snapshot
    wins. Otherwise the canonical model id is passed through, but the
    canonical trainer still requires ``--allow-download`` before it can use
    the remote id.
    """

    configured = os.environ.get("CHAPPIE_UNSLOTH_MODEL_ID", "").strip()
    if configured:
        return configured
    if (REPO_ROOT / DEFAULT_LOCAL_MODEL).is_dir():
        return str(DEFAULT_LOCAL_MODEL)
    return DEFAULT_MODEL_ID


def _has_option(argv: Sequence[str], *names: str) -> bool:
    """Return whether an argparse option is present, including ``--x=value``."""

    return any(
        token == name or token.startswith(f"{name}=")
        for token in argv
        for name in names
    )


def _translate_legacy_aliases(argv: Iterable[str]) -> list[str]:
    """Translate the two option names accepted by the historical script."""

    translated: list[str] = []
    for token in argv:
        if token == "--model-name":
            translated.append("--model-id")
        elif token.startswith("--model-name="):
            translated.append("--model-id=" + token.split("=", 1)[1])
        elif token == "--data-path":
            translated.append("--dataset")
        elif token.startswith("--data-path="):
            translated.append("--dataset=" + token.split("=", 1)[1])
        elif token == "--no-packing":
            # The canonical parser defaults to packing off. Consuming this
            # legacy convenience flag therefore produces the desired result
            # without adding a second parser implementation.
            continue
        else:
            translated.append(token)
    return translated


def _build_canonical_argv(argv: Sequence[str]) -> list[str]:
    """Build canonical trainer arguments with safe legacy defaults.

    Defaults are prepended so an explicitly supplied canonical argument wins
    through normal argparse last-value behavior. The wrapper's defaults are
    repository-local where possible and never include ``--allow-download``.
    """

    translated = _translate_legacy_aliases(argv)
    packing_explicit = _has_option(argv, "--packing", "--no-packing")
    defaults: list[str] = []

    if not _has_option(translated, "--model-id"):
        defaults.extend(["--model-id", _configured_model_id()])
    if not _has_option(translated, "--dataset"):
        defaults.extend(["--dataset", str(REPO_ROOT / DEFAULT_DATASET)])
    if not _has_option(translated, "--output-dir"):
        defaults.extend(["--output-dir", str(REPO_ROOT / DEFAULT_OUTPUT_DIR)])
    if not _has_option(translated, "--max-seq-length"):
        defaults.extend(["--max-seq-length", str(MAX_SEQ_LENGTH)])
    if not _has_option(translated, "--load-in-4bit", "--no-load-in-4bit"):
        defaults.append("--load-in-4bit" if LOAD_IN_4BIT else "--no-load-in-4bit")
    if not _has_option(translated, "--determinism"):
        defaults.extend(["--determinism", "soft"])
    if not _has_option(translated, "--seed"):
        defaults.extend(["--seed", "42"])
    if not packing_explicit:
        # Preserve the historical script's packing behavior while allowing
        # the explicit legacy --no-packing escape hatch above.
        defaults.append("--packing")

    return defaults + translated


def _load_canonical_trainer():
    """Import the canonical trainer only after the wrapper is actually run."""

    repo_root_text = str(REPO_ROOT)
    if repo_root_text not in sys.path:
        sys.path.insert(0, repo_root_text)
    return importlib.import_module("scripts.train_unsloth")


def _print_legacy_help_notice() -> None:
    print(
        "Chappie legacy compatibility entrypoint; training is delegated to "
        "scripts/train_unsloth.py."
    )
    print(
        "Legacy aliases: --model-name=... -> --model-id=...; "
        "--data-path=... -> --dataset=...; --no-packing is supported."
    )
    print(
        "No model download is enabled by default. Use a local model path or "
        "pass --allow-download explicitly."
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Delegate execution to the canonical parameterized Unsloth trainer."""

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    canonical_argv = _build_canonical_argv(raw_argv)
    if "--help" in raw_argv or "-h" in raw_argv:
        _print_legacy_help_notice()

    trainer = _load_canonical_trainer()
    original_argv = sys.argv
    try:
        sys.argv = [str(Path(trainer.__file__).resolve()), *canonical_argv]
        trainer.main()
    finally:
        sys.argv = original_argv


if __name__ == "__main__":
    main()
