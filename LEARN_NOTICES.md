# LEARN_NOTICES.md

Purpose:
- Fast onboarding snapshot for the next Codex.
- Capture stable project knowledge before context compaction.

## Project snapshot (short)
- Chappie is a non-autonomous, GPU-first orchestration system for LLM data curation.
- Architecture is layered: Interface -> Orchestration -> Pipeline/Workflows -> Knowledge -> Security -> Recovery/Observability -> Storage.
- Core intent: deterministic, auditable flows (no external action without explicit user intent).

## Working copies (local)
- Base: /home/christoph/Dokumente/chappie
- Day 2: /home/christoph/Dokumente/chappie-work
- Clean start target: /home/christoph/Dokumente/chappie_git (seeded from chappie + staged merges)

## Key entry points
- scripts/run_chappie.py (main entry; mode router)
- scripts/run_chappie_continue.py (resume last run)
- workflows/data_curation_pipeline.py (pipeline core)
- scripts/pipeline_builder.py (plan + preflight)
- scripts/chappie_todo.py (todo runner)
- scripts/chappie_llm_train.py (KB builder)
- scripts/chappie_fetch.py (search + download)
- scripts/jetson_deploy.py (deploy helper)

## Main modes (run_chappie)
- cli, workflow, llm-pipeline, llm-interface, rkc, overview, log-report, model-registry, assistant-builder.

## Pipeline essentials
- Lite vs full: full uses custom-llm-lab/data_curator; lite uses internal steps only.
- Typical full steps: search -> download -> scan -> manifest -> classify -> verify -> build -> transcribe -> extract -> chunk -> dedup -> teach -> quality -> evaluate -> train.
- Outputs per run:
  - pipeline_manifest.json (checkpointed per step)
  - pipeline_status.json (live snapshot)
  - pipeline_summary.json (final summary, also on failure)
  - pipeline_events.jsonl (step events)
- Resume:
  - --pipeline-run-id auto-resumes if manifest exists (disable with --pipeline-no-auto-resume).
  - run_chappie_continue.py uses session_state.json.

## Knowledge layer
- Deterministic LLM interface (template + KB lookup), no external model required.
- KB built from teaching_units.jsonl via scripts/chappie_llm_train.py.
- KB profiles: docs vs code (settings control profile and paths).

## Security layer (non-optional)
- Access Guard: passphrase gate for internet features (persistent/session/derived modes).
- AG-CA: certs with scopes + TTL + trust tracking.
- Network policy: blocks unsafe schemes/hosts/ports; logs to security_events.jsonl.
- Module integrity: hash ledger + optional restore from capsules.

## Storage map (high level)
- storage/pipelines/<run_id>/ (pipeline workspace)
- storage/artifacts/ (workflow and execution outputs)
- storage/logs/ (human_summary.log + security_events.jsonl)
- storage/llm/ (knowledge_base*.jsonl)
- storage/todo/ (pipeline_todo.json + logs)
- storage/errors/ (fatal_errors.jsonl)
- storage/diagnostics/ (health reports)

## Courses (active in chappie-work)
- kurs_chappie (01-12): CLI, storage, Access Guard, workflows, pipeline lite/full, harvest, transcribe/OCR, teaching units, deterministic LLM interface, todo runner, deploy basics.
- kurs_chappie_advanced (13-24): settings deep dive, pipeline builder/preflight, resume/session state, AG-CA, logs/error policy, integrity/capsules, training adapter/backends, KB profiles, UI layers/task manager, hub policy, jetson deploy advanced, todo scaling.
- kurs_chappie_complete (01-05): full architecture + reference + checklist tied to CHAPPIE_INVENTORY.
- kurs_chappie_projects (01-06): offline pipeline, teaching KB, safe harvest, automation, USB deploy, observability.

## custom-llm-lab/data_curator note
- Data curator scripts are user-built (the .py scripts, not model weights).
- Consider reusing selected scripts for Chappie where it reduces duplication.

## Diff snapshot: chappie (base) vs chappie-work (day 2)
Top-level (only in chappie-work):
- CHAPPIE_LOGIC.md
- CONTEXT_CAPSULE.md
- README.backup_20251230_005104.md
- testsuite.py
- custom-llm-lab - Data curation script review-full

Top-level (changed in both):
- README.md
- BENUTZER_DOKUMENTATION.md
- ENTWICKLER_DOKUMENTATION.md
- CHAPPIE_PROJEKT_DOKUMENTATION.md
- CURATION_PLAYBOOK.md
- final_plan.md
- LEARN_BOOK.md

chappie_core (new in chappie-work):
- access_guard.py, access_guard_ca.py, download_backends.py, hub_server.py,
  interface_events.py, interface_manager.py, jetson_deploy.py,
  llm_interface.py, llm_knowledge_base.py, lock_registry.py, log_router.py,
  module_integrity.py, network_policy.py, pipeline_builder.py,
  pipeline_preflight.py, task_manager.py, training_adapter.py, transfer_supervisor.py
- changed: benchmark.py, error_reporting.py, model_manager.py, profiles.py,
  recovery.py, session_state.py, settings_store.py

interfaces (new/changed in chappie-work):
- new: layers/, prompt_templates.py, start_menu.py, ui_theme.py
- changed: assistant_cli.py, cli.py, help_content.py, llm_booster.py,
  llm_tool_runner.py, __init__.py

scripts (new/changed in chappie-work):
- new: auto_pipebuilder_verifier.py, chappie_fetch.py, chappie_hub.py,
  chappie_llm_train.py, chappie_todo.py, filter_by_keywords.py,
  hub_policy_check.py, jetson_deploy.py, pipeline_builder.py,
  symbol_index.py, sync_chappie_dirs.py, test_data_curator.py,
  workflow_registry.py
- changed: diagnostics.py, mistral_download.py, refine_teaching_units.py,
  run_chappie.py, run_chappie_continue.py, transcribe_media.py

workflows (changed):
- workflows/data_curation_pipeline.py

tests (new/changed in chappie-work):
- new: test_access_guard.py, test_data_curator_script.py, test_filter_by_keywords.py,
  test_hub_server.py, test_llm_interface.py, test_lock_registry.py,
  test_pipeline_builder.py, test_pipeline_preflight.py, test_search_scoring.py
- changed: test_help_content.py, test_transcribe_media.py

## chappie_git validation (2026-01-01)
- Full testsuite: 77 passed (testsuite.py -q).
- Lite pipeline smoke (example_single_input) completed:
  - run_id 20260101_034220_f2b73618
  - steps: scan, manifest, transcribe, teach, export_ready, quality, evaluate
  - outputs: scan_index.jsonl, dataset_manifest.json, transcribed_text.jsonl,
    teaching_units.jsonl, training_ready_units.jsonl, quality_report.json,
    eval_report.json, curriculum_index.json
  - teach_quality kept 0/2 units due to low overlap; fallback used; pipeline still completed.
- Settings change to make lite pipeline stable by default:
  - storage/settings.json -> pipeline_defaults.teach_llm: false
  - Reason: defaults had teach_llm=true with Mistral-7B and CUDA OOM in refine_teaching_units.py.
  - Re-enable teach LLM per run via --pipeline-teach-llm when desired.

- Data curator syntax check:
  - python scripts/test_data_curator.py --root custom-llm-lab/data_curator --skip-dir venv
  - Result: 42 passed, 0 failed.
  - Note: without --skip-dir venv, a Python 3.13 site-packages test file fails syntax.

- Lite pipeline with train stub (example_single_input) reached train step but initial run timed out and left locks:
  - run_id 20260101_034725_036f91c7
  - Pipeline outputs exist; train stub metadata written to trained_model/train_stub.json.
  - Resume required --pipeline-no-locks because lock files remained after timeout.
  - Lock files to watch: storage/locks/gpu.lock and storage/locks/pipeline_20260101_034725_036f91c7.lock.

- Full pipeline (external steps) minimal run succeeded:
  - run_id 20260101_035501_8d8f950d
  - steps: scan, manifest, classify, verify, build
  - used --pipeline-auto-verify and --pipeline-no-locks
  - outputs: classified.jsonl, classified_verified.jsonl, train_candidates.jsonl

- LockRegistry fix:
  - stale locks now cleared if PID is not alive; fallback to file mtime when timestamp missing.
  - tests updated in tests/test_lock_registry.py.
- run_chappie change:
  - --pipeline-train-stub now overrides pipeline_train_engine defaults.
- Lite pipeline (normal locks) completed with stub training:
  - run_id 20260101_041201_ef41b6a4
  - steps: search, download, scan, manifest, transcribe, teach, export_ready, quality, evaluate, train
  - outputs: trained_model/train_stub.json
- Full pipeline (normal locks) minimal run:
  - run_id 20260101_041228_59c6f41e
  - steps: scan, manifest, classify, verify, build
  - used --pipeline-auto-verify
- Hub policy check (scripts/hub_policy_check.py):
  - bind ok for 127.0.0.1:8844; port free
  - ufw active; nftables/firewalld inactive
- Base updates (brain/sensory consolidation):
  - Added chappie_core/system_probe.py for CPU/RAM/GPU probes.
  - Sidebar, chappie_todo, diagnostics now reuse system_probe helpers.
  - Added chappie_core/event_log.py and wired hub/todo event logs to it.
  - Hub tests: tests/test_hub_server.py passed after changes.
- Mistral startup control:
  - storage/settings.json: auto_start_mistral=false, llm_doctor_on_start=false to prevent model load on CLI start.
  - Mistral copilot accepts quit_llm/quit-llm/exit_llm to return to CLI.
  - storage/settings.json: auto_boost=false and auto_boost_llm_answer=false to avoid LLM load on plain CLI input.
- Startup banner:
  - interfaces/help_content.py now reflects LLM-Front aktiv/deaktiviert based on settings.
- Todo runner:
  - scripts/chappie_todo.py now auto-creates storage/todo/pipeline_todo.json if missing.
  - Restored todo plan from chappie-work to chappie_git (pipeline_todo.json with tasks).
  - CLI supports todo-list (or "todo list") to print tasks without running them.
  - CLI now prompts to run todo in foreground or background.
  - scripts/chappie_todo.py validates tasks; todo-check prints missing scripts/placeholders.
  - Fix: treat todo_max_parallel <= 0 as "unset" to avoid scheduler stall; todo run 20260101_052212_087c1c completed and logs are in storage/todo/logs.
  - Placeholder inputs for disabled tasks set under storage/todo/placeholders; Projektideen dir created so todo-check is clean.
  - Todo placeholder paths now point to example_input/example_notes.md where applicable; sample media + input jsonl seeded under storage/todo/placeholders.
  - Placeholder detection now matches only PATH_TO_/REPLACE_/TODO_/CHANGEME prefixes (avoids false positives with todo_ticket).
  - Ticket tasks now run scripts/todo_ticket.py checks; requires_gpu flags cleared for ticket checks to keep runs sequential.
  - Latest sequential todo run: 20260103_193936_97b134 (completed).

- New todo ticket harness:
  - scripts/todo_ticket.py implements checks for A1/A2/A3/A5/A6/A7 tickets (locks, resume, GPU gate, AG/CA, logging, snapshots, UI wiring).
  - A1.3 check expects run_chappie to exit non-zero on fatal errors.

- Training adapter wiring:
  - Added scripts/train_transformers.py (stub/dry-run) and scripts/train_nemo_stub.py.
  - chappie_core/training_adapter.py now points transformers/nemo engines to these scripts.

- run_chappie exit codes:
  - scripts/run_chappie.py now returns non-zero on fatal errors and 130 on user interrupt.

- Lifecycle persistence:
  - chappie_core/lifecycle.py now persists state to storage/lifecycle_state.json (configurable).

- Search engine scaffold:
  - chappie_core/search_engine.py provides a provider registry + policy filter; tests cover basics.
  - chappie_core/search_providers.py adds a SearxNG provider with policy gating; tests cover provider wiring.
  - workflows/data_curation_pipeline.py uses SearxNGProvider for the searxng search step.
  - tests/test_pipeline_search_searxng.py covers the pipeline integration (provider + policy hook).

- Test gating:
  - custom-llm-lab/data_curator/test_generate.py skips unless CHAPPIE_RUN_CUSTOM_LLM_LAB_TESTS=1 is set.

- Transcribe output split + performance preset:
  - scripts/transcribe_media.py supports per-file output mode and splits long text into chunks.
  - workflows/data_curation_pipeline.py selects per-file output for max-performance/auto large runs and handles dirs.
  - settings add pipeline_defaults.performance_preset and performance_large_run_threshold; CLI + assistant wizard wired.

- Quality gate keywords:
  - scripts/quality_gate.py can filter using dataset-provided keywords (keywords field, min hits configurable).
  - run_chappie + pipeline spec can enable dataset keyword filtering for quality runs.
  - scripts/add_dataset_keywords.py can inject keyword lists into JSONL datasets.
  - pipeline defaults now support pipeline_source for repeatable local runs.

- Task visibility:
  - TaskManager persists tasks to storage/tasks/tasks.json and CLI can follow logs via task follow <id>.
  - Task IDs now auto-skip existing task_*.log files to avoid overwriting logs.
  - Sidebar CPU line now uses CPU: prefix for alignment with RAM/GPU.

- Booster web search gating:
  - interfaces/llm_booster.py now enforces Access Guard + network policy before SearxNG fetch.

- Execution pipeline contract tests:
  - tests/test_execution_pipeline_contract.py checks artifacts + rejection paths.

- Search providers + network policy:
  - Added FTP/Gopher search in the pipeline + assistant/harvest wizards.
  - Network policy now supports allow_ftp/allow_gopher; settings example updated.

- Pipeline progressive overlap:
  - pipeline_defaults now include progressive_enabled with CLI edit support.
  - run_chappie flags --pipeline-progressive/--pipeline-no-progressive added.

- Pipeline skip + menu shortcuts:
  - CLI command skip_step writes pipeline_skip.json to skip the current step.
  - menu now renders the main menu with shortcut list.

- FTP/Gopher seed hosts:
  - settings.example.json now includes ftp_seed_hosts/gopher_seed_hosts.
  - run_chappie supports --ftp-seed-host / --gopher-seed-host.
  - Added SEED_HOSTS.md with curated FTP/Gopher/HTTPS candidates.

- Archie/Veronica providers:
  - Added search_provider=archie/veronica with settings + CLI args.
  - Archie uses HTTP URL template; Veronica uses gopher host + selector.
  - Archie falls back to web discovery + seed hosts when no URL is set.
  - New ftp-auto provider runs web discovery and then FTP crawl.
- Search modules:
  - Added search_modules config section with per-provider enable + defaults (ftp-auto, ftp, gopher, veronica, searxng, duckduckgo, qbittorrent, archie).
- Status audit:
  - Added STATUS_AUDIT.md covering final_plan + user notes + CLI smoke check.
- Resume manifest bootstrap:
  - Pipeline now creates a pending manifest before locks; resume proceeds even if manifest was missing.
- Assistant wizard parity:
  - Assistant/harvest/internet pipelines now execute via scripts/run_chappie.py for consistent CLI output.
  - Wizard runs use timestamp+uuid run_id values; workspace roots derived from settings.
- Pipeline skip improvements:
  - skip_step is now checked during scan/download/teach/evaluate loops to exit the current step.
  - Teaching unit builder now uses _run_script so skip requests terminate the subprocess.
- Task log numbering:
  - TaskManager re-syncs task_*.log counters before allocating a new task id.
- Task manager UX:
  - tasks list now shows pipeline step + ETA estimates based on historical step durations.
  - Added task info + attach controls (/stop, /skip, /send) with interactive log follow.
  - Pipeline shortcut runs include an explicit pipeline run_id in the task label.
  - Background tasks now keep stdin open so `task send` can forward input when supported.
- Transcribe performance:
  - Auto preset flips to max-performance on large runs; stats record requested vs effective preset.
- Pipeline status:
  - pipeline_status.json now includes current_step_started_at to improve ETA estimates.
- Docs:
  - CHAPPIE_LOGIC step flow now includes init_db/ingest_units/export_ready/wrap.
  - Pipeline help mentions the skip_step runtime command.
- Resume validation:
  - Interrupt/resume smoke run completed (resume_interrupt4) and manifest/summary present.
- Network policy coverage:
  - Added pipeline search tests to ensure openweb/archie/ftp/gopher/veronica are blocked when policy disallows.
- OCR defaults:
  - Tesseract OCR default language is now deu+eng (pipeline defaults + local settings).
  - Diagnostics now show OCR default language and highlight missing tesseract language packs.
- Batch curation:
  - Default OCR engine switched to tesseract to avoid easyocr dependency errors.
- Training candidates:
  - build_training_set now uses dataset/item keywords if provided; otherwise keeps all ALLOW entries.
- Transcribe robustness:
  - transcribe_media now logs per-file failures and skips them instead of aborting the run.
  - Garbage transcripts (e.g., punctuation-only) are detected and retried with a fallback engine.
- Ingest resume fix:
  - ingest_units now writes an ingest_units.done marker and skips only when units already exist.
  - Avoids resume skipping ingestion just because data_curator.db exists.
- KB refresh:
  - Added scripts/kb_refresh.py to rebuild docs/code KBs using build_teaching_units + chappie_llm_train.
  - CLI: `kb` command + start menu entry wired for background refresh.
- CLI:
  - `stop`/`cancel` now interrupts the latest background task (avoids auto-boost on stop).
  - Mistral copilot receives a shortcut/command cheat sheet and suggests CMD lines.
- Task logs:
  - TaskManager now allocates logs with exclusive create to avoid overwriting existing task_*.log files.
- Resume robustness:
  - Pipeline interrupts now write manifest/status with state "stopped" and resume status "interrupted".
  - run_chappie_continue restarts fresh if the manifest is missing instead of failing.
- Quality gate defaults:
  - pipeline_defaults.quality_keywords_from_dataset now defaults to true.
- Pipeline cleanup:
  - Added scripts/pipeline_cleanup.py (dry-run by default) + help/scripts/pipeline_cleanup.py.md.
- Pipeline builder:
  - New template: mistral-copilot-training (docs/courses + stub training args).
- Tests:
  - pytest tests/test_transcribe_media.py tests/test_pipeline_builder.py
- JSONL outputs:
  - extract/chunk/dedup now support per-file output (like transcribe) to avoid huge single JSONL lines.
  - extract_content now splits long records (default 10k chars) with chunk_index/chunk_count.
  - transcribed per-file outputs are appended into extracted per-file files during merge.
  - extracted_text.jsonl is auto-merged from per-file outputs for backward compatibility.
- Performance:
  - extract_content streams input and writes per-file outputs per item (fewer open/close ops).
  - clean_and_chunk + deduplicate_chunks use orjson when available for faster JSON.
  - transcribe supports faster-whisper tuning (batch/beam/compute_type/vad_filter).
  - chunk/dedup can use external rust engines via --pipeline-*-engine flags.
  - optional Parquet mirror for extract/chunk/dedup via --pipeline-parquet-mirror.
- PDF images:
  - pdf_images now prefers per-page renders via pdftoppm to avoid thousands of line-images.
- Transcribe:
  - ffmpeg audio extraction logs error details and retries with tolerant flags on failure.
  - ffprobe precheck skips media without audio streams (or invalid containers) early.
  - invalid media is appended to a per-run denylist (transcribe_denylist.txt).
- Performance tooling:
  - Added scripts/pipeline_profiler.py to estimate step throughput from existing runs.

## Known blockers from previous notes (verify on this host)
- CUDA/NVML unstable on this machine (torch.cuda.is_available = false); GPU-first steps may fail.
- Hub server socket bind may be blocked by OS policy (localhost bind PermissionError).
- Jetson SSH may be blocked by WLAN isolation; USB deploy is the safe fallback.

## Non-negotiables
- No autonomous external actions.
- GPU-first: CPU fallback only with explicit --allow-cpu.
- Access Guard gates all internet features.
- Keep ASCII-first in new docs.
