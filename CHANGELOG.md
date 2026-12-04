# Chappie changelog

## 1.0.4 — portable manual installation

- Upgrade the packaging toolchain in the documented manual setup so older
  system-Pip versions build and identify the package correctly.
- Keep the package and runtime identity versions synchronized at 1.0.4.

## 1.0.3 — reproducible offline verification release

- Clarified the proprietary evaluation-only license directly in the README.
- Added a prominent model-free, GPU-free, network-free first-run demo path.
- Kept the public release identity and runtime version synchronized at 1.0.3.

## 1.0.2 — offline verification foundation

- Added a model-free `scripts/demo.py` workflow-validation receipt for fresh
  checkouts.
- Added a regression check that keeps package and runtime identity versions in
  sync.

## 1.0.1 — reproducible public release maintenance

- Added CI coverage for Rust formatting/unit tests, bootstrap smoke tests, and
  wheel data inspection across the supported Python matrix.
- Packaged the CLI command schema and workflow examples in built wheels.
- Deferred the optional `faster-whisper` import until media transcription is
  requested, so lightweight CLI and text-only modes work in a core install.
- Made the Llama installer follow the selected or active virtual environment.
- Replaced deprecated UTC timestamp calls while preserving the existing
  serialized UTC format.
- Regenerated public release provenance without exposing private working-state
  inventories.

## 1.0.0 — complete source baseline

This entry describes the complete source baseline for the public release.

### Runtime and pipeline

- Hardened the supported `scripts/run_chappie_tmux.py -- --mode ...` launcher,
  child exit-code propagation, CLI menu dispatch, workflow selection, resume,
  and validation-only behavior.
- Made deterministic Lite and Full pipeline paths explicit, including the
  Rust chunk/dedup engines, local tokenizer resolution, provenance, coverage,
  and fail-closed export behavior.
- Added extraction diagnostics that distinguish successful PDF fallbacks from
  unrecovered failures; real extraction failures now stop the pipeline.
- Added portable local-model references and explicit GPU/CPU fallback gates to
  the training/refinement helpers.
- The Transformers adapter now loads local files only by default; missing
  models and GPU out-of-memory conditions are explicit failures.
- The legacy Mistral Unsloth entrypoint now delegates to the canonical trainer
  without import-time model loading and preserves its old option aliases.

### Teaching units

- Added stable source/unit provenance, deterministic quality gates, curriculum
  and RKC metadata, gold fixtures, manual-review decisions, and regression
  evaluation reports.
- The deterministic builder no longer mistakes Markdown horizontal rules for
  a complete bullet list. Course completion/marketing boilerplate is routed to
  explicit review flags, and `audit_teaching_units.py` can record rubric
  decisions by stable unit ID.
- The deterministic builder now defaults to 4,000-character source windows
  and a 6,000-character extractive output budget, substantially reducing
  avoidable truncation while keeping every remaining boundary case fail-closed.
- The quality gate now records deterministic extractive source coverage and
  exact output-line fidelity, routing incomplete or non-source lines to review.
- The source audit now resolves inventory-relative paths and treats ambiguous
  duplicate basenames as review instead of claiming false coverage.
- Added a bounded Teaching-Unit review-packet generator with explicit pending
  rubric fields, evidence excerpts, and no-promotion semantics.
- Training now filters quality/provenance review states centrally and in all
  local trainers, including stubs; the deprecated wrapper override cannot
  re-enable review data.
- Full curator export collapses review history to the newest decision, routes
  exact duplicate text groups to review, and validates resume markers against
  database/input/export hashes.
- The lexical quality checks are deliberately not presented as semantic proof;
  human review remains required for claims of factual or semantic perfection.

### Optional backends

- Added a pinned llama.cpp installer and the `.[llama]` Python extra, with CPU
  and CUDA variants documented separately.
- Ollama is not a Chappie 1.0 prerequisite, provider, or standard-pipeline
  dependency. Unsupported legacy extractor files are excluded from the public release.
- Historical local Transformer critic/generator modules now load lazily and
  require an explicit local model directory instead of failing at import.

### Release hygiene

- Public export is source-only and excludes runtime data, models, caches,
  credentials, and local working state.
- The release must be exported and tested from the final committed source
  revision. GitHub push/tag/release remains a separate, user-approved action.
