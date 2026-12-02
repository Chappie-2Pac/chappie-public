# Chappie changelog

## 1.0.0 — complete source baseline

This entry describes the complete source baseline prepared for the first
public release. It is not a claim that a GitHub tag or release has already
been published.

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
  dependency. Historical Ollama extractor files remain only as private archive
  code and are excluded from the public release.
- Historical local Transformer critic/generator modules now load lazily and
  require an explicit local model directory instead of failing at import.

### Release hygiene

- Public export is source-only and excludes runtime data, models, caches,
  credentials, and private working notes.
- The release must be exported and tested from the final committed source
  revision. GitHub push/tag/release remains a separate, user-approved action.
