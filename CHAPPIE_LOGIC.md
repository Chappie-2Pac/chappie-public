# Chappie Logic (Architecture + Module Interaction)

## Short intro (compact)
Chappie is a layered, GPU-first orchestration system. It runs deterministic flows
for data curation and LLM preparation, protects network access with security gates,
and keeps every step traceable. It is not autonomous: no external action happens
without explicit user intent.

## Quick mental model
- **Interface layer**: CLI, start menu, status bar, sidebar, live status.
- **Orchestration layer**: entrypoint + pipeline/workflow/todo runners.
- **Security layer**: Access Guard, AG-CA certs, network policy, module integrity.
- **Pipeline layer**: DataCurationPipeline (lite/full, step-based, resumable).
- **Knowledge layer**: deterministic LLM interface + knowledge base (KB).
- **Recovery/observability**: logs, fatal errors, recovery hooks, session_state.
- **Storage layer**: artifacts, diagnostics, pipeline workspaces, logs.

---

## Detailed explanation

### 1) Startup flow (single tmux launcher)
`scripts/run_chappie_tmux.py` is the only user-facing runtime entrypoint.
It creates the two-column tmux session and starts the internal dispatcher
`scripts/run_chappie.py` in the main pane. The dispatcher loads settings,
applies an optional hardware profile (e.g. Jetson), runs diagnostics,
initializes security gates, then dispatches to a mode:
CLI, workflow, pipeline, LLM interface, etc.
Dataset explorer runs as a separate mode for coverage/quality summaries.

Key decisions during startup:
- **GPU-first**: if a step needs GPU, CPU fallback is only allowed with `--allow-cpu`.
- **Access Guard**: internet actions require a passphrase; derived mode can rekey.
- **Profiles**: Jetson profile sets GPU-oriented defaults.

### 2) Interface layer (CLI and UI layers)
The interface layer is stacked and event-driven:
- **Start menu**: letter shortcuts map to actions.
- **Sidebar/status bar**: lightweight hardware/status snapshots.
- **Live status**: pipeline/workflow events stream to the UI.
- **Dataset Explorer**: TUI summary for coverage/quality/lineage when invoked.
- **LLM-Front**: currently disabled by policy (setting `llm_front_enabled=false`).

The interface does not run business logic; it calls orchestrators.

### 3) Workflow layer (YAML actions)
Workflows provide repeatable, declarative tasks:
- Defined in YAML (`workflows/examples/`).
- Executed by the workflow runner (`--mode workflow`).
- Output is saved as artifacts in `storage/artifacts/`.

Workflows are useful for documentation or analysis flows that do not need the
full data pipeline.

### 4) Pipeline layer (DataCurationPipeline)
`workflows/data_curation_pipeline.py` orchestrates the data pipeline.
It is step-based and resumable. Two modes:
- **Lite**: internal steps only (no external curator).
- **Full**: uses `custom-llm-lab/data_curator` for deeper curation.

Typical step flow (full):
1) search -> download
2) scan -> manifest
3) classify -> verify -> build
4) transcribe -> extract -> chunk -> dedup
5) teach -> init_db -> ingest_units -> export_ready
6) quality -> evaluate -> wrap
7) train (optional)

Key outputs per run:
- `pipeline_manifest.json` (checkpointed per step)
- `pipeline_status.json` (live snapshot)
- `pipeline_summary.json` (final summary, also written on failure)

Resume behavior:
- `--pipeline-resume` forces resume from an existing manifest.
- Auto-resume triggers when `--pipeline-run-id` points to an existing manifest
  unless `--pipeline-no-auto-resume` is set.

### 5) Knowledge layer (deterministic LLM interface)
Chappie provides a deterministic LLM interface:
- Templates + KB lookup; no model required.
- KB built from teaching units (`scripts/chappie_llm_train.py`).
- Settings select the KB profile (docs vs code).

This layer provides fast, traceable answers that do not depend on a model.

### 6) Security layer
Security gates are mandatory:
- **Access Guard**: blocks network features without a passphrase.
- **AG-CA**: issues scoped certs with TTL + trust tracking.
- **Network policy**: blocks unsafe URLs/hosts/ports.
- **Module integrity**: hashes core modules, warns on mismatch.

All security events are logged to `storage/logs/security_events.jsonl`.

### 7) Recovery + observability
Chappie logs everything needed to recover or debug:
- `log_router` writes human-readable + structured logs.
- `error_reporting` + `recovery` track fatal errors and recovery hints.
- `session_state.json` stores the last resume entry for continuation.

These systems are designed to keep pipelines reproducible and debuggable.

### 8) Storage layout (conceptual)
- `storage/pipelines/<run_id>/`: pipeline data + status/summary.
- `storage/pipelines/<run_id>/dataset_version.json`: dataset lineage snapshot per run.
- `storage/artifacts/`: workflow outputs + reports.
- `storage/logs/`: security + human summary logs.
- `storage/llm/`: KB files for deterministic LLM interface.

### 9) External tooling
Chappie integrates with optional tools:
- `custom-llm-lab/data_curator` for full curation steps.
- `aria2c`/`transmission` for torrents, `tesseract` for OCR.
- LLM providers (transformers/llama_cpp) for teach/train steps.

External tools are isolated behind the pipeline layer and security gates.

### 10) Jetson deploy flow
The deploy helper (`scripts/jetson_deploy.py`) builds rsync plans and syncs
code + selected storage. Settings in `storage/settings.json` provide defaults:
`jetson_host`, `jetson_user`, `jetson_port`, `jetson_target_root`.
Local/USB transport skips SSH and copies to a target path directly
(`--transport local --target-root /run/media/<user>/USB/chappie`).

---

## Extension points (where to add new capabilities)
- Add new pipeline steps in `workflows/data_curation_pipeline.py`.
- Add new pipeline templates in `chappie_core/pipeline_builder.py`.
- Add new CLI/UI layers in `interfaces/`.
- Add new training backends in `scripts/train_*.py` and the adapter registry.

This keeps Chappie modular and preserves the layered design.
