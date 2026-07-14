# Phase B (Beta) - Status & Outstanding Work

- **Audit-ready Report Schema** (quality/coverage/eval): Pipeline Summary, Audit Bundle und Registry sollen ein konsistentes Schema mit Lineage-Verknüpfung liefern. Plan: Schema definieren, Summary/Bundle/Tests anpassen.
- **Run Templates / Presets**: Template Packager + Pipeline Builder brauchen explizite Flag-/Step-Metadaten pro Preset. Plan: Paketmetadata erweitern, Preview/CLI testen, Dokumentation aktualisieren.
- **Training Manifest Linkage**: Jede Training-Registry-Zeile benötigt dataset_version → lineage_id → export/ model-Verweise. Plan: Registry-Einträge erweitern, Validierung testen, Dokumentation ergänzen.
  (done: `_register_training_run` schreibt dataset_version/lineage + training_report/export/model info and appends `storage/run_model_index.jsonl`; docs describe the linkage.)
- **Run → Dataset → Model Index**: Ergänzende indexierte Datei, die `run_id`, `dataset_version`, `lineage_id`, `model_id`, `training_report` verbindet, plus CLI-Helper und Tests.
- **Schema/Diff Tests**: Golden-lineage/diff sowie report-schema Tests sicherstellen (besser als bisher). Plan: Fixture-Suites + Schema Checks + Diff*-Validierung schreiben.

## chappie_core/

## chappie_core/
- Dataset lineage core: version metadata, provenance chain, and lineage IDs.
  (partial: dataset_version.json + training report hash/args)
  (done: Added `chappie_core.lineage.compute_lineage_id`, record `lineage_id`/hash/diff in `dataset_version.json`, register the file in the training manifest, and append `storage/dataset_versions.jsonl` entries.)
- Plan: strengthen lineage core by emitting a deterministic `lineage_id` hash, storing it alongside the version, wiring it into the training registry, and surfacing it in reports/ explorer (test via new dataset_explorer test).
- Dataset registry hooks for training/eval outputs (source -> units -> train). (partial: training registry entries)
  (done: training registry entries now reference `dataset_version` paths & lineage IDs, and the audit bundle manifest copies the metadata.)
- Audit-ready report schema (quality/coverage/eval) for each run.
- CLI/Batch-Curation now normalizes repeated `--pipeline-train-arg`/`--train-arg` tokens to `--pipeline-train-arg=...` before parsing so training-script flags that start with `--` never trigger `argparse` errors (done).
- Dataset Explorer now surfaces dataset diffs (added/removed/unchanged/limited) + previous run references, rounding out the lineage reporting in the IDE layer (done).

## workflows/
- Lineage export + diff step wiring for pipeline outputs. (partial: dataset_version.json + overview diff)
  (done: `workflows/data_curation_pipeline.py` uses `compute_lineage_id`, writes `dataset_version.json`, registers the path, writes index entries, and `_build_dataset_version_diff` is wired into the overview.)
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

- ## storage/
- Canonical paths for lineage snapshots and dataset versions.
-   (partial: per-run dataset_version.json + storage/training registry)
-   (done: added `storage/dataset_versions.jsonl` index; every run appends metadata; `scripts/dataset_index.py` inspects it.)
- Index files for run -> dataset -> model mapping. (partial: training registry)
-   (done: new `storage/run_model_index.jsonl` + `scripts/run_model_index.py` expose the mapping, and `_register_training_run` keeps them in sync.)
- Index files for run -> dataset -> model mapping. (partial: training registry)

## tests/
- Lineage export/diff tests (golden sample runs).
- Report schema validation tests.
