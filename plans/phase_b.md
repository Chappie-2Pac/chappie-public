# Phase B (Beta) - Plan by Folder

## chappie_core/
- Dataset lineage core: version metadata, provenance chain, and lineage IDs. (partial: training report hash + parsed args)
- Dataset registry hooks for training/eval outputs (source -> units -> train).
- Audit-ready report schema (quality/coverage/eval) for each run.

## workflows/
- Lineage export + diff step wiring for pipeline outputs.
- Run templates: preset bundles with explicit steps, defaults, and flags.
- Training manifest linkage (dataset -> model -> report).

## interfaces/
- Dataset explorer (TUI/CLI): coverage, quality, provenance, diff summaries.
- Run template chooser + preset preview for pipeline runs.

## scripts/
- Lineage diff CLI (A vs B) with human-readable report output. (partial: training report diff harness + scripts/lineage_diff.py)
- Template packager + validator for presets.

## storage/
- Canonical paths for lineage snapshots and dataset versions.
- Index files for run -> dataset -> model mapping.

## tests/
- Lineage export/diff tests (golden sample runs).
- Report schema validation tests.
