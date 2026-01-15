# CODEX_NOTES.md

Purpose: consolidated notes from a full repo deep-dive so context is not lost.
Last updated: 2026-01-15

## Scope read
- Top-level docs: `README.md`, `CHAPPIE_LOGIC.md`, `CHAPPIE_EXECUTION_CONTRACT.md`,
  `BENUTZER_DOKUMENTATION.md`, `ENTWICKLER_DOKUMENTATION.md`, `CHAPPIE_PROJEKT_DOKUMENTATION.md`,
  `CURATION_PLAYBOOK.md`, `final_plan.md`, `CHAPPIE_10_10_MANIFEST.md`,
  `CHAPPIE_DOMINANCE_BLUEPRINT.md`, `LEARN_BOOK.md`, `LEARN_NOTICES.md`,
  `CONTEXT_CAPSULE.md`, `STATUS_AUDIT.md`, `HANDOFF_CODEX.md`.
- Core code: `chappie_core/*` (access guard, network policy, pipeline, recovery, hub, KB).
- Interfaces: `interfaces/*` (CLI, assistant wizard, LLM interfaces, tools, UI layers, help).
- Workflows: `workflows/*` + `workflows/examples/*.yaml`.
- Scripts: all major entrypoints/utilities in `scripts/` (pipeline, transcribe, teach, train, hub).
- Memory/reasoning: `memory/*`, `reasoning/*`.
- Tests: `tests/*` (unit coverage for access guard, pipeline, workflows, tools, memory).
- custom-llm-lab: `custom-llm-lab/data_curator/*` core scripts (scan/classify/build/extract/chunk/dedup/teach).
- Courses: `kurs_chappie*` (baseline, advanced, projects, complete checklists).
- Inventory: `CHAPPIE_INVENTORY.md` (top section), rust tools readme + main.rs for chunk/dedup.

## System map (high level)
- Entry point: `scripts/run_chappie.py` (modes: cli, workflow, llm-pipeline, llm-interface, etc).
- Pipeline core: `workflows/data_curation_pipeline.py` (step-based, resumable, lite/full).
- Security gate: `chappie_core/access_guard.py` + `chappie_core/network_policy.py`.
- Settings defaults: `chappie_core/settings_store.py` -> `storage/settings.json`.
- Hub server: `chappie_core/hub_server.py` (HTTP API + job registry).
- Interface stack: `interfaces/cli.py` + `interfaces/layers/*` + `chappie_core/interface_manager.py`.
- Dataset explorer: `chappie_core/dataset_explorer.py` + `interfaces/layers/dataset_explorer.py`.

## Pipeline flow (lite vs full)
- Lite mode: internal scripts only (scan -> manifest -> transcribe -> teach -> quality -> eval -> train).
- Full mode: uses `custom-llm-lab/data_curator` scripts for classify/build/extract/chunk/dedup/teach/export.
- Pipeline outputs: `storage/pipelines/<run_id>/pipeline_manifest.json`,
  `pipeline_status.json`, `pipeline_summary.json`, `pipeline_events.jsonl`, plus data artifacts.
- Resume uses `storage/session_state.json` and `scripts/run_chappie_continue.py`.

## custom-llm-lab integration
- Data curator scripts assume cwd workspace and read/write JSONL files (scan_index, classified,
  train_candidates, extracted_text, train_chunks, train_chunks_dedup, teaching_units).
- DuckDB pipeline: `init_db.py`, `ingest_*`, `chunk_extractions.py`, `export_training_ready_units.py`.
- LLM-assisted steps use local Ollama HTTP (requests) in `teaching_unit_extractor.py`,
  `teaching_unit_critic.py`, `llm_instruction_builder.py`, `validate_llm.py`.
- Training example: `train_mistral_unsloth.py` (local unsloth, 4bit, low VRAM).

## custom-llm-lab standalone flow (typical)
- scan -> classify_llm (rules) -> validate_llm (ollama) -> build_training_set
  -> extract_content -> clean_and_chunk -> deduplicate_chunks
  -> teaching_unit_extractor (ollama) -> teaching_unit_critic (ollama)
  -> init_db/ingest_* -> export_training_ready_units -> wrap_for_mistral_instruct
  -> train_mistral_unsloth.

## Security & policy
- Access Guard gate: `ensure_access_guard()` in `scripts/run_chappie.py` and `scripts/chappie_fetch.py`.
- Network policy enforced for pipeline search/download providers and searxng.
- AG-CA: `chappie_core/access_guard_ca.py` (cert issuance, usage logging, revocation).
- Module integrity + capsules: `chappie_core/module_integrity.py`, `chappie_core/recovery.py`.

## Observability & recovery
- Log router writes human + security logs (`chappie_core/log_router.py`).
- Error reporting: `chappie_core/error_reporting.py` (fatal_errors.jsonl).
- Recovery state: `storage/recovery_state.json`; benchmark overrides via `chappie_core/benchmark.py`.
- Task manager + background tasks: `chappie_core/task_manager.py` and CLI task commands.

## LLM interface & booster
- Deterministic KB search: `chappie_core/llm_knowledge_base.py`.
- KB builder: `scripts/chappie_llm_train.py` (creates `storage/llm/knowledge_base*.jsonl`).
- LLM interface CLI overrides: `--llm-kb-profile` / `--llm-kb-path` map to context overrides.
- Booster: `interfaces/llm_booster.py` (tools + memory + optional web search).
- LLM providers: `interfaces/transformers_llm.py`, `interfaces/llama_cpp_llm.py`.

## Training & adapters
- Adapter layer: `chappie_core/training_adapter.py` (stub/unsloth/transformers/nemo).
- Training scripts: `scripts/train_stub.py`, `scripts/train_unsloth.py`,
  `scripts/train_transformers.py`, `scripts/train_nemo_stub.py`.
- Training outputs now include `training_report.json` + `training_export.json` for status/export.
- Transformers backend runs a minimal fine-tune when deps are present (GPU-first).

## Jetson profile
- Jetson GPU-only preflight now covers training engines in addition to transcribe/teach.
- Benchmark runner applies per-step overrides (transcribe/teach) after GPU overload signals.

## Automation & utilities
- Pipeline builder + preflight: `scripts/pipeline_builder.py`, `chappie_core/pipeline_preflight.py`.
- Dataset explorer: `scripts/dataset_explorer.py` (TTY TUI via `--mode dataset-explorer`).
- Preset bundling: `scripts/template_packager.py`.
- Todo runner: `scripts/chappie_todo.py` with ticket checks in `scripts/todo_ticket.py`.
- Todo runner defaults include KB refresh + KB verify tasks (disabled by default).
- Transcription: `scripts/transcribe_media.py` + `chappie_core/fast_transcriber.py`.
- Batch curation: `scripts/batch_curation.py` (staging + pipeline).
- KB refresh: `scripts/kb_refresh.py`; symbol index: `scripts/symbol_index.py`.
- Jetson deploy: `scripts/jetson_deploy.py` + `scripts/sync_chappie_dirs.py`.

## Tests coverage (high level)
- Access guard, network policy, search providers, pipeline scoring/preflight.
- Workflow validation and LLM workflow artifact write.
- LLM tools/tool runner/booster, memory + RKC gating.
- Transcribe media (text/html/pdfimages), dedup, teaching unit builder.

## Potential gaps / watchouts
- ~~Access Guard coverage: some network-capable scripts use requests without guard/policy.~~
  (done: guard_url + ensure_access_guard + network policy checks re-audited).
- ~~`chappie_core/model_manager.download_from_url()` uses urllib without Access Guard.~~
  (done: network policy enforced; Access Guard gated at entrypoints).
- ~~custom-llm-lab scripts still include hard-coded defaults (eg `scan.py` uses `~/Downloads`).~~
  (done: `scan.py` uses `--root`/`CHAPPIE_SCAN_ROOT`).
- batch_curation auto-installs system/pip deps (network) when `--auto-install` is used.

## Test run notes (2026-01-10)
- Manual dataset: `storage/test_input/test_mix_20260110_233454` (9 files).
- Pipeline run: `storage/pipelines/20260110_223541_972dacae`.
- Scan filter dropped `porn_test_video.mp4` (deny keyword `*porn*`), 8 files kept.
- Transcribe wrote 5 records; extracted output present for pdf/md/srt/video.
- After installing deps (`beautifulsoup4`, `python-docx`, `python-pptx`), extract includes
  docx/pptx; HTML + ipynb still missing (follow-up: verify content/parse errors).
- Re-ran extract after `extract_ipynb` fallback: ipynb now extracted (Colab HTML page text).
- HTML sample is a redirect-only page; extract returns empty text (expected).
- PDF extract now works after installing `pdfminer.six` in `.venv` (48 chunks from sample PDF).
- Applied fixes: `scripts/transcribe_media.py` now mkdirs per-file output parents;
  `workflows/data_curation_pipeline.py` falls back to `python3/python` if `sys.executable` missing.
- Searched for hard-coded `/home/christoph/Downloads/custom-llm-lab` paths; none found in repo.
- Per-file transcribe test wrote to nested output path successfully
  (`storage/test_output/transcribed_perfile_test/nested/sub/kurs_chappie_index.jsonl`).
- `.venv` now has full `requirements.txt` installed (incl. llm extras), so `scripts/transcribe_media.py`
  should run inside `.venv`.
- Pipeline reliability: lock-acquire failures now write pipeline status/summary and emit a pipeline_error,
  and manifest checkpoints include lock events.
- A1.1 hardening: extract per-file outputs overwrite on rerun (avoid duplicates), output skip checks
  now prefer existing dir/file across transcribe/extract/chunk/dedup, and extract markers track
  transcribe-merge state with resume-safe merging.
- A1.1 progressive resume test (`a1_1_resume_test4`): `step_parallel` now emitted after moving
  parallel decision to the transcribe step; interrupted after extract; resume skipped extract,
  completed transcribe, and merge updated `extract.done` with transcribe marker metadata.
- Fixed async transcribe resume failure: removed stray `event` reference in `_wait_async_step`
  that caused `pipeline_error` after async step completion.
- A1.3 GPU-first resume: `--allow-cpu` now persisted in resume args so `run_chappie_continue.py`
  honors CPU allowance when resuming.
- A2.1 Access Guard coverage: assistant CLI now gates network runs; todo tickets
  a2-1/a2-2/a2-3 pass.
- A3.1/A3.2: resume now honors error_policy for retries/GPU overload; workflow events always
  written with per-run human logs, and hub job events write a human log.
- Desktop logs noted prior failures: per-file transcribe output path missing dirs,
  and run_chappie_continue using stale venv path `/home/christoph/Dokumente/chappie/.venv/bin/python`.

## Phase A sequential checklist (persistent)
- [x] A2.1: Access Guard coverage for fetch/pipeline/hub/qb-cli.
- [x] A2.2: AG-CA enforcement for hub + cert lifecycle checks.
- [x] A2.3: Network policy profiles + CLI allowlist UI.
- [x] A3.1: Fatal-error policy (retry/backoff + GPU overload) wired for resume runs.
- [x] A3.2: Human/event logs consistent across pipeline/workflow/hub.
- [x] A4.1: KB profile selection per setting/context (CLI overrides + settings example).
- [x] A4.2: KB refresh + verification tasks seeded in todo runner + ticket check.
- [x] A5.1: Training adapter interface with status/export reporting.
- [x] A5.2: Transformers/Unsloth backend wired with GPU-first gate.
- [x] A5.3: NeMo stub registered.
- [x] A6.1: Jetson GPU-only preflight (includes training engines).
- [x] A6.2: Benchmark + auto-tuning per pipeline step.
- [x] A2.4: Add Access Guard + NetworkPolicy to `chappie_core/model_manager.py` downloads
  (align `download_model` signature with `scripts/run_chappie.py` usage).
- [x] A2.4: Add Access Guard + NetworkPolicy to `scripts/mistral_download.py`.
- [x] A2.4/A2.5: Gate `scripts/refine_teaching_units.py` (openai/ollama) with Access Guard
  and explicit localhost policy checks.
- [x] A2.4/A2.5: Gate custom-llm-lab LLM scripts (ollama/openai) with Access Guard and
  explicit localhost policy checks.
- [x] A2.6: Require explicit auto-install in `scripts/batch_curation.py`, and log to
  security log when auto-install is used.
- [x] Docs/help updates if new flags or behavior are introduced.

## Network-capable scripts (guard/policy candidates)
- `scripts/refine_teaching_units.py` (openai/ollama HTTP).
- `scripts/mistral_download.py` (huggingface snapshot).
- `chappie_core/model_manager.py` (download_from_url).
- `custom-llm-lab/data_curator/teaching_unit_extractor.py` (ollama).
- `custom-llm-lab/data_curator/teaching_unit_critic.py` (ollama).
- `custom-llm-lab/data_curator/llm_instruction_builder.py` (ollama).
- `custom-llm-lab/data_curator/validate_llm.py` (ollama).

## Hub server (API snapshot)
- Endpoints: `/health`, `/status`, `/jobs`, `/jobs/<id>`, `/jobs/<id>/stop`, `/pipeline/run`.
- Payloads are sanitized for tokens/passwords; job events stored in `storage/hub/jobs_events.jsonl`.

## Course docs (quick map)
- `kurs_chappie/*`: onboarding and basic run-throughs.
- `kurs_chappie_advanced/*`: settings, preflight, resume, AG-CA, logs, hub, Jetson.
- `kurs_chappie_projects/*`: end-to-end projects (offline pipeline, KB, safe harvest, automation, deploy).
- `kurs_chappie_complete/*`: full reference + inventory checklist.
