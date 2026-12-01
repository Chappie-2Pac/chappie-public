# Chappie Project Glossary

This public glossary replaces private development notebooks and session handoff
documents. It describes the terms used by the complete Chappie source release.

## Core terms

- **Access Guard**: the explicit policy gate for network, model, filesystem, and
  other externally visible actions.
- **GPU-first**: GPU execution is preferred where a capability requires it;
  Chappie does not silently switch to CPU operation.
- **Non-autonomous**: Chappie executes user-directed tasks and does not create
  its own goals or authorize external actions on its own.
- **STM / MTM / LTM**: short-term, medium-term, and long-term memory layers.
- **RKC**: the reasoning/knowledge/constraint checks used by the reasoning and
  verification layers.
- **Teaching unit**: a provenance-aware training example produced by the
  curation and quality pipeline.
- **Lineage**: the trace connecting source material, transformations, quality
  decisions, datasets, and derived artifacts.
- **Lite / full pipeline**: offline/local curation mode versus the integrated
  pipeline with optional network, transcription, LLM, and training stages.

## Public-release boundary

The source release contains the implementation, tests, examples, and technical
documentation. Runtime datasets, models, weights, credentials, caches, logs,
and host-specific state remain local and are intentionally not part of Git.
