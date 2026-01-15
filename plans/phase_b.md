# Phase B (Beta) - Plan by Folder

## chappie_core/
- Dataset lineage core: version metadata, provenance chain, and lineage IDs.
  (partial: dataset_version.json + training report hash/args)
- Plan: strengthen lineage core by emitting a deterministic `lineage_id` hash, storing it alongside the version, wiring it into the training registry, and surfacing it in reports/ explorer (test via new dataset_explorer test).
- Dataset registry hooks for training/eval outputs (source -> units -> train). (partial: training registry entries)
- Audit-ready report schema (quality/coverage/eval) for each run.

## workflows/
- Lineage export + diff step wiring for pipeline outputs. (partial: dataset_version.json + overview diff)
- Run templates: preset bundles with explicit steps, defaults, and flags. (partial: pipeline presets)
- Training manifest linkage (dataset -> model -> report). (partial: training report/export)

## interfaces/
- Dataset explorer (TUI/CLI): coverage, quality, provenance, diff summaries.
  (partial: CLI summary + TUI view + dataset_explorer unit test + lineage_id in summary)
- ~~Run template chooser + preset preview for pipeline runs.~~
  (done: pipeline_builder supports preset selection + preview)

## scripts/
- Lineage diff CLI (A vs B) with human-readable report output. (done: scripts/lineage_diff.py)
- Training eval diff for report comparisons (strict by default). (done: scripts/training_eval.py)
- Audit bundle packager for pipeline reports. (done: scripts/audit_bundle.py)
- ~~Template packager + validator for presets.~~ (done: scripts/template_packager.py)

## storage/
- Canonical paths for lineage snapshots and dataset versions.
  (partial: per-run dataset_version.json + storage/training registry)
- Index files for run -> dataset -> model mapping. (partial: training registry)

## tests/
- Lineage export/diff tests (golden sample runs).
- Report schema validation tests.
