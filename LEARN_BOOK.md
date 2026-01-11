# LEARN_BOOK.md

Goal: working notes while building full understanding of the codebase.
These notes track what is understood, what is still unknown, and what to read next.

Last updated: 2025-12-30
Understanding status (subjective): 94 / 100

## To-do (next)

- GPU (low priority, last): run CUDA smoke tests (transcribe + teach) once GPU load is stable.
- GPU (low priority, last): verify CUDA/torch/ollama integration on laptop (nvidia-smi + torch cuda + ollama status).
- GPU (low priority, last): resume the pending pipeline run when the system is stable.
- Doc sync: keep README + Benutzer/Entwickler docs aligned with new security + todo runner.
- LLM interface: keep KB refreshed after large pipeline runs.
- Roadmap updated in final_plan.md (Must/Wish/Optional + competition goals).
- Execution Backlog added in final_plan.md (Phase A/B/C + dependencies).
- Concrete todo tickets added to `storage/todo/pipeline_todo.json` (A1-A7 + KB tasks).

## Current understanding

- Project identity
  - Non autonomous core. No external actions without user.
  - Execution Contract in `CHAPPIE_EXECUTION_CONTRACT.md` defines pipeline stages and artifacts.
  - Ursprung: Tool zur Hilfe beim Aufbau eines Senior:innen-Chatbots (n8n Orchestrierung).

- Entry point
  - `scripts/run_chappie.py` loads config, applies profile (incl Jetson), runs diagnostics,
    instantiates `ChappieCore`, dispatches by `--mode`, and handles shutdown.
  - Supported modes: cli, rkc, llm-download, llm-pipeline, memory, workflow, artifacts, etc.

- CLI
  - `interfaces/cli.py` prints main menu banner, offers resume, then auto-starts LLM front
    if settings allow. Otherwise starts Mistral if enabled.
  - `quit_llm` shows the main menu; letter shortcuts (A/B/C/...) trigger actions.
  - Help content is from `interfaces/help_content.py`; HELP_TOPICS drive menu + help.

- LLM front
  - `interfaces/llm_front.py` is a separate session with its own commands.
  - It calls the booster, can orchestrate tool calls, and supports gibber mode.
- LLM interface
  - `chappie_core/llm_interface.py` can enrich deterministic responses with a knowledge base.
  - Knowledge base is JSONL at `storage/llm/knowledge_base.jsonl`, built by `scripts/chappie_llm_train.py`.

- Settings
  - Defaults in `chappie_core/settings_store.py`, persisted in `storage/settings.json`.
  - Settings control auto-start LLM front, auto-start Mistral, booster behavior, and CLI output.

- Core execution
  - `chappie_core/core.py` wraps `ExecutionPipeline` and enforces lifecycle checks.
  - `chappie_core/execution_pipeline.py` builds plan, decomposes, verifies, then
    writes artifacts and memory records per execution.

- Error reporting / recovery
  - `chappie_core/error_reporting.py` writes fatal_errors.jsonl with error_id + context.
  - `chappie_core/recovery.py` tracks GPU overloads + last step in recovery_state.json.
  - `chappie_core/benchmark.py` recommends pipeline overrides after GPU overload.
- Error policy
  - `error_policy` in `storage/settings.json` controls retry steps + backoff.
  - Session resume now tracks step progress in `storage/session_state.json`.

- Constraints
  - `chappie_core/constraints.py` enforces immutable constraints and capability allowlist.
  - Execution pipeline validates capabilities against constraints before planning.

- Memory
  - `memory/memory_manager.py` writes via STM, persists if enabled, and migrates to MTM/LTM.
  - RKC decisions are attached to metadata if RKC is enabled.

- Pipeline and workflows
  - `workflows/data_curation_pipeline.py` orchestrates steps with lite/full modes.
  - Lite mode skips external curator steps; steps can be overridden explicitly.
  - Pipeline writes pipeline_events.jsonl and manifest error_id on failures.
  - Jetson profile lives in `chappie_core/profiles.py` (llama_cpp defaults).

- Artifacts
  - `artifacts/artifact.py` defines the JSON payload and metadata shape.
  - `artifacts/persistence.py` writes artifacts to `storage/artifacts` with type+id filenames.

- Workflow framework
  - `workflows/workflow_base.py` defines lifecycle and state transitions.
  - `workflows/workflow_loader.py` provides a registry + factory for workflows.
  - `workflows/rkc_curation.py` implements a minimal RKC workflow and optional artifact write.

- LLM tools
  - `interfaces/tool_router.py` registers and dispatches deterministic read-only tools.
  - `interfaces/llm_tools.py` defines tools for project map, file read, memory search,
    artifacts list, and latest pipeline summary.

- Workflow runner (YAML)
  - `scripts/run_chappie.py` validates YAML against supported actions and constraints.
  - Artifacts written by workflows are registered in `storage/artifacts/workflow_versions.json`.
  - Example workflows save to `storage/artifacts/workflow_examples` (see `workflows/examples/*.yaml`).

## Observations from a local run

- Diagnostics reported GPU available earlier; latest CLI smoke run reported GPU not detected.
- Auto-start Mistral is enabled in settings, so the CLI started in Mistral by default.
- Quit flow triggers shutdown sequence and writes memory snapshot.
- Overview shows LLM provider=transformers and external curator path exists.
- Memory stats reported empty STM/MTM/LTM at time of check.
- Artifacts listing shows at least one `execution_summary` in storage.
- Memory query returned at least one execution record in STM.
 - CLI smoke run emitted torch CUDA init warnings and diagnostics said GPU not detected.
 - Log-report shows pipeline_events.jsonl only for new runs.
- `nvidia-smi` failed to initialize NVML (unknown error).
- torch reports cuda unavailable (cudaGetDeviceCount error 304).

## Tests executed (commands + outcome)

- `python scripts/pipeline_builder.py --template jetson-deploy-preflight --preflight`
  - OK. Template rendered, preflight ok=0 warn=0 error=0; resume pending detected.
- `python scripts/auto_pipebuilder_verifier.py --template jetson-deploy-preflight`
  - OK. sources + pipeline flags validated.
- `python scripts/run_chappie.py --mode overview --overview-limit 2`
  - OK. Reports registry entries and recent pipeline runs.
- `python scripts/run_chappie.py --mode memory-stats`
  - OK. All layers empty.
- `python scripts/run_chappie.py --mode artifacts --artifact-type execution_summary`
  - OK. At least one summary artifact found.
- `python scripts/run_chappie.py --mode llm-pipeline --no-run-settings --pipeline-task "Smoke pipeline" --pipeline-source example_input --pipeline-allow "*.md" --pipeline-lite --pipeline-step scan --pipeline-step manifest --pipeline-step transcribe --pipeline-print-summary`
  - OK. Only 1 file kept (md); transcribe produced `transcribed_text.jsonl` (or `transcribed_text/`) and `dataset_version.json`.
- `python scripts/run_chappie.py --mode workflow --workflow-path workflows/examples/01_self_inspection.yaml --workflow-validate-only`
  - OK. YAML validated.
- `python scripts/run_chappie.py --mode memory-query --memory-text "Chappie" --memory-limit 3`
  - OK. Returned 1 STM record summary.
- `python scripts/run_chappie.py --mode llm-pipeline --no-run-settings --pipeline-task "Smoke pipeline 2" --pipeline-source example_input --pipeline-allow "*.md" --pipeline-lite --pipeline-step scan --pipeline-step manifest --pipeline-print-summary`
  - OK. scan+manifest completed; dataset_manifest written.
- `python -m py_compile chappie_core/error_reporting.py chappie_core/recovery.py chappie_core/benchmark.py workflows/data_curation_pipeline.py scripts/run_chappie.py scripts/run_chappie_continue.py interfaces/help_content.py interfaces/cli.py`
  - OK. Syntax check.
- `printf "J\nquit\n" | python scripts/run_chappie.py --mode cli`
  - OK. Main menu rendered; J shortcut listed docs; shutdown sequence completed.
- `python scripts/run_chappie.py --mode log-report`
  - OK. No events for older run (expected if pipeline_events.jsonl missing).
- `python scripts/run_chappie.py --mode llm-pipeline --no-run-settings --pipeline-task "Smoke pipeline menu" --pipeline-source example_input --pipeline-allow "*.md" --pipeline-lite --pipeline-step scan --pipeline-step manifest --pipeline-print-summary`
  - OK. Run id 20251229_210620_d57ddc03; scan+manifest completed; pipeline_events.jsonl written.
- `python scripts/run_chappie.py --mode log-report --log-run-id 20251229_210620_d57ddc03`
  - OK. 6 events (pipeline_start, step_start/end, pipeline_complete).
- `nvidia-smi`
  - Failed: "Failed to initialize NVML: Unknown Error".
- `python -c "import torch; print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no-cuda')"`
  - OK. cuda_available=False, device=no-cuda; warnings about cudaGetDeviceCount (error 304).
- `python -m py_compile scripts/run_chappie.py scripts/run_chappie_continue.py`
  - OK. Syntax check.
- `python -m py_compile scripts/diagnostics.py`
  - OK. Syntax check.
- `python -m py_compile interfaces/help_content.py interfaces/cli.py testsuite.py`
  - OK. Syntax check.
- `python scripts/run_chappie.py --mode llm-pipeline --no-run-settings --pipeline-task "GPU smoke teach" --pipeline-source example_input --pipeline-allow "*.md" --pipeline-lite --pipeline-step scan --pipeline-step teach --pipeline-teach-llm --pipeline-teach-llm-max-units 1`
  - Timed out while loading checkpoint shards (GPU warnings, model load in progress).
- `python scripts/run_chappie.py --mode llm-pipeline --no-run-settings --pipeline-task "GPU smoke teach" --pipeline-source example_input --pipeline-allow "*.md" --pipeline-lite --pipeline-step scan --pipeline-step teach --pipeline-teach-llm --pipeline-teach-llm-provider transformers --pipeline-teach-llm-model-id storage/models/Qwen__Qwen2.5-3B-Instruct --pipeline-teach-llm-quantization 4bit --pipeline-teach-llm-max-tokens 64 --pipeline-teach-llm-max-units 1 --pipeline-print-summary`
  - Failed: model id path treated as HF repo id (HFValidationError). Teach step aborted.
- `python testsuite.py -q`
  - OK. 46 passed (tests/ only; default now forces tests/ even with flags).
- `python testsuite.py tests/test_help_content.py -q`
  - OK. 5 passed.
- `python testsuite.py`
  - OK. 46 passed (tests/ only).
- `python scripts/chappie_llm_train.py --input storage/pipelines/20251229_070406_c9ef327c/teaching_units.jsonl --output storage/llm/knowledge_base.jsonl --dedup`
  - OK. Wrote 5000 entries.
- `python scripts/build_teaching_units.py --source README.md --source BENUTZER_DOKUMENTATION.md --source ENTWICKLER_DOKUMENTATION.md --source LEARN_BOOK.md --source CHAPPIE_EXECUTION_CONTRACT.md --source CHAPPIE_PROJEKT_DOKUMENTATION.md --source CHAPPIE_INVENTORY.md --source CURATION_PLAYBOOK.md --source CONTEXT_CAPSULE.md --source final_plan.md --output storage/llm/chappie_docs_units.jsonl`
  - OK. Wrote 121 teaching units (Chappie docs only).
- `python scripts/chappie_llm_train.py --input storage/llm/chappie_docs_units.jsonl --output storage/llm/knowledge_base.jsonl --dedup`
  - OK. Wrote 121 entries (Chappie-only KB).
- `python scripts/build_teaching_units.py --source README.md --source BENUTZER_DOKUMENTATION.md --source ENTWICKLER_DOKUMENTATION.md --source LEARN_BOOK.md --source CHAPPIE_EXECUTION_CONTRACT.md --source CHAPPIE_PROJEKT_DOKUMENTATION.md --source CHAPPIE_INVENTORY.md --source CURATION_PLAYBOOK.md --source CONTEXT_CAPSULE.md --source final_plan.md --source MISTRAL_COPILOT_DRAFT.md --source help --source assistants --source Projektideen --output storage/llm/chappie_training_units.jsonl`
  - OK. Wrote 305 teaching units (docs + help + assistants + ideas).
- `python scripts/chappie_llm_train.py --input storage/llm/chappie_training_units.jsonl --output storage/llm/knowledge_base.jsonl --dedup`
  - OK. Wrote 305 entries (Chappie KB from docs + help).
- `python scripts/build_teaching_units.py --source chappie_core --source interfaces --source workflows --source scripts --source memory --source reasoning --source tests --allow-ext .py --allow-ext .yaml --allow-ext .yml --allow-ext .toml --output storage/llm/chappie_code_units.jsonl`
  - OK. Wrote 143 teaching units (code layer).
- `python scripts/chappie_llm_train.py --input storage/llm/chappie_code_units.jsonl --output storage/llm/knowledge_base_code.jsonl --dedup`
  - OK. Wrote 143 entries (code-only KB).
- `python scripts/run_chappie.py --mode llm-interface --llm-prompt "Status?"`
  - OK. Knowledge hits rendered in deterministic response.
- Settings update: `llm_interface_kb_top_k=3`, `llm_interface_kb_min_score=0.2` in `storage/settings.json`.
- `python scripts/chappie_todo.py --plan storage/todo/pipeline_todo.json --mode max-performance --skip-gpu --max-parallel 1`
  - OK. Ran A1/A3 ticket placeholders + jetson-preflight-lite; GPU task skipped.
- `python -m py_compile chappie_core/error_reporting.py chappie_core/session_state.py chappie_core/log_router.py workflows/data_curation_pipeline.py scripts/run_chappie.py`
  - OK. Syntax check after A1/A3 updates.
- `ps -eo pid,ppid,cmd | rg -i "run_chappie|refine_teaching_units|llm-pipeline|data_curator|pytest|testsuite|chappie"`
  - Active processes include custom-llm-lab teaching_unit_extractor + run_chappie resume + refine_teaching_units.

## Self-questions (increasing difficulty) + answers

1) What is the end-to-end startup path in CLI mode?
   - `scripts/run_chappie.py` loads config, applies profile (explicit or Jetson prompt),
     runs diagnostics/LLM doctor, builds `ChappieCore`, then starts `ChappieCLI.run()`.
   - Approach: traced main() in `scripts/run_chappie.py` and entrypoint into `interfaces/cli.py`.

2) How does the CLI decide what appears on startup?
   - `interfaces/cli.py` prints `render_welcome`, offers resume if a pending run exists,
     then auto-starts LLM front if enabled or Mistral if enabled.
   - Approach: read `ChappieCLI.run()` and `_offer_resume()` in `interfaces/cli.py`.

3) What are the exact stages in the execution pipeline?
   - `ExecutionPipeline.execute()` validates instruction and capabilities, builds plan,
     decomposes steps, verifies steps, sets status, then writes artifacts and memory.
   - Approach: reviewed `chappie_core/execution_pipeline.py` and followed the call flow.

4) Where are capabilities allowed or rejected?
   - `ConstraintKernel.validate_capability()` uses `constraints.ALLOWED_CAPABILITIES`.
     `ExecutionPipeline` rejects if allowed list is empty or invalid.
   - Approach: read `chappie_core/constraints.py` and the capability checks in the pipeline.

5) How are memory writes handled and how does RKC integrate?
   - `MemoryManager.write()` -> `store_record()` -> `curate_record()` (RKC decision).
     Records go to STM, may migrate to MTM/LTM based on fill/importance.
   - Approach: traced `memory/memory_manager.py` write path and RKC hooks.

6) How does the data pipeline choose steps, and what does lite mode do?
   - `_resolve_steps()` uses explicit steps if provided; otherwise defaults.
     Lite mode removes external curator steps (classify/build/extract/etc).
   - Approach: read `_resolve_steps()` and `EXTERNAL_STEPS` in `workflows/data_curation_pipeline.py`.

7) How is the Jetson profile applied and what does it change?
   - `scripts/run_chappie.py:_maybe_apply_jetson_profile` prompts once and writes
     `storage/settings.json`. `chappie_core/profiles.py` sets llama_cpp defaults.
   - Approach: inspected `chappie_core/profiles.py` and `_maybe_apply_jetson_profile()`.

8) What artifacts are always produced during execution?
   - `execution_plan` and `execution_summary` JSON artifacts are saved under
     `storage/artifacts/`, plus a memory record with the execution id.
   - Approach: followed `_save_artifacts()` and `_store_memory()` in `ExecutionPipeline`.

9) How would letter-based CLI shortcuts be wired today?
   - `interfaces/help_content.py` defines letter topics, but `interfaces/cli.py`
     does not map single-letter inputs to actions yet; that logic would live in
     `_handle_command`.
   - Approach: compared help topics with CLI command parsing logic in `interfaces/cli.py`.

10) How are artifacts serialized and where are they stored?
    - `Artifact.to_dict()` defines the JSON schema and `save_artifact()` writes
      `storage/artifacts/<type>_<id>.json`. Approach: inspected `artifacts/artifact.py`
      and `artifacts/persistence.py` to trace write path.

11) What is the workflow lifecycle and where does state live?
    - `WorkflowBase` enforces CREATED->RUNNING->COMPLETED (or PAUSED/FAILED/CANCELLED)
      and stores mutable state in `self.context`. Approach: read `workflows/workflow_base.py`
      and verified transition guards.

12) How are workflows registered and instantiated?
    - `WorkflowLoader` registers classes and can lazy-load via dotted import paths,
      then returns instances via `create()`. Approach: read `workflows/workflow_loader.py`
      and traced `register_from_path`.

13) Which tool calls are available to the LLM front and how are they restricted?
    - ToolRouter exposes read-only tools: project map, file read, memory search,
      artifacts list, latest pipeline summary. These resolve paths inside project root
      only. Approach: read `interfaces/llm_tools.py` and `interfaces/tool_router.py`.

14) How does pipeline configuration affect runtime without prompts?
    - `_apply_pipeline_defaults()` reads `storage/settings.json` defaults even with
      `--no-run-settings`, so flags like teach_llm can be enabled unless steps omit it.
      Approach: read `scripts/run_chappie.py` default application and validated the
      step list short-circuits expensive steps.

15) What do example workflows do and where do they save artifacts?
    - `workflows/examples/*.yaml` define actions like analyze.structure, document.generate,
      and llm.generate, and save outputs to `storage/artifacts/workflow_examples/...`.
      Approach: inspected each example YAML for steps and storage.save_to.

16) How does the workflow runner validate and execute YAML workflows?
    - `_validate_workflow()` enforces supported actions and required fields; `_run_workflow()`
      executes steps, builds context, and writes markdown artifacts. Versions are tracked
      via `_register_workflow_artifact()` in `storage/artifacts/workflow_versions.json`.
      Approach: read `scripts/run_chappie.py` workflow runner functions.

17) How does `llm.generate` in workflows integrate memory/tools/booster?
    - For `llm.generate`, the runner builds context, optionally queries memory, optionally
      runs the booster (with optional LLM), and then uses `LLMToolRunner` with a tool router.
      Approach: traced the `llm.generate` branch in `_run_workflow()` and tool setup.

## Open questions / unknowns

- Whether any Jetson sync scripts already exist in `scripts/`.
  - Initial grep found none; only profile handling exists in core + run_chappie.

## Next files to inspect

- `scripts/` for deploy/sync helpers (if any outside current grep)
- `tests/` for constraints, workflow, and pipeline coverage patterns

## Notes for Jetson deployment

- Docs mention Jetson sync tools and rsync in `scripts/`, but not yet verified.
- Need to locate any Jetson specific scripts or profiles beyond `jetson-orin-nano`.

## GPU support map (current)

- Chappie core: CPU orchestrator; GPU used by configured backends.
- LLM inference: llama.cpp (GPU layers) or transformers (torch cuda).
- Teach-LLM refinement: `scripts/refine_teaching_units.py` uses llama.cpp/transformers (GPU-capable).
- Transcribe: faster-whisper/whisper GPU if device=cuda; Vosk is CPU-only.
- OCR: tesseract CPU-only; easyocr can use GPU (torch).
- Training: Unsloth GPU (torch); `train_stub` is CPU placeholder.
- External curator: `teaching_unit_extractor.py` uses Ollama; GPU depends on Ollama, not enforced.
- Pipeline scan/manifest/quality/evaluate/RKC are CPU data steps.

## Plan for remaining 8%

1) Jetson deploy path: scan `scripts/` for any sync/deploy helpers; note gaps.
2) Pipeline GPU audit: verify transcribe + teach_llm steps never fall back to CPU. (done: enforce cuda + teach_llm device)
3) External curator integration: trace `custom-llm-lab` path assumptions and overrides. (done: local repo fallback)
4) Dependency map: confirm CUDA/torch/llama.cpp touchpoints and document in README/LEARN_BOOK.
5) Resume flow: validate session_state + recovery_state interplay for pipeline restarts.

## Recent changes

- Fatal error reporting + pipeline events (JSONL).
- Recovery state + benchmark overrides for GPU overload.
- CLI main menu with letter shortcuts.
- Jetson profile sets device=cuda.
- Help docs updated for CLI, pipeline, and new core modules.
- GPU check now uses torch only for transformers; nvidia-smi/llama-cli otherwise.
- Diagnostics GPU check skips torch when provider != transformers.
- teach_llm now passes device to refine script; pipeline enforces cuda when allow_cpu is false.
- curator root defaults to ./custom-llm-lab/data_curator (project path); override via --pipeline-curator-root.
- CLI status bar (5 lines) shows context + shortcuts.
- Added testsuite.py (pytest runner) and help entry.
- Live status monitor for pipeline/workflow (`--live-status`, auto-benchmark refresh).
- Access Guard for internet features (passphrase via settings/CLI/env/flags).
- Access Guard now guards Assistant internet runs too.
- New scripts: `scripts/filter_by_keywords.py` and `scripts/test_data_curator.py`.
- PDF image extraction adds placeholders + saved images (`--pipeline-transcribe-pdf-images`).
- Harvest Wizard (R) for guided internet harvesting + pipeline runs.
- Startmenue (Windows-Style) with virtual folders added via interfaces/start_menu.py.
- Chappie Browser/Terminal + Venv/Docker tools exposed in Startmenue.
- Pipeline locks (lock_registry) added for GPU/inbox/run-id protection.
- UI theme helpers (spinner/progress) added via interfaces/ui_theme.py.
- Search-Result scoring (score + score_hits) added in data_curation_pipeline.
- README.md draft refresh created; previous version backed up in README.backup_20251230_005104.md.

## Cortex quickstart (condensed)

- Chappie is an orchestration core: CLI + workflows + pipelines + artifacts + memory.
- The data curation pipeline (lite/full) is the main build engine; it produces `teaching_units.jsonl`.
- Workflows are YAML-driven and run inside `scripts/run_chappie.py`.
- Access Guard wraps any internet feature (web search / torrents).
- GPU is preferred for LLM/refine/transcribe; CPU is explicit fallback only.
- The CLI entrypoint is `scripts/run_chappie.py`; it fans out to pipeline, workflows, tools, and diagnostics.
- The Harvest Wizard is the guided entry for internet search + download + pipeline runs.

## Parallelization design (draft)

Goal: safe parallel runs without corrupting workspace or starving GPU/RAM.

Phase 1 (lock + queue):
- Add lock registry (`storage/locks/*.lock`) for exclusive resources (GPU, inbox, workspace).
- Introduce a small scheduler to serialize exclusive steps.

Phase 2 (pipeline sharding):
- Split scan/transcribe/extract into file batches (chunk size based on RAM).
- Worker pool with per-stage concurrency caps (e.g. 1x GPU, 2x IO).

Phase 3 (DAG + resumption):
- Represent pipeline as DAG with prerequisites and auto-trigger next stage.
- Resume markers per shard to avoid rework after crash/retry.

## Search scoring updates

- Pipeline search supports policy modes: rank/filter/topk/auto (with min/top_k params).
- Auto mode recommends a policy based on result count + download/lite/quality settings.
- Comparison run (synthetic results) verified mode behavior; searxng not reachable at http://localhost:8080 (curl 000).
- Live run attempt (searxng search): failed with `urlopen error [Errno 1] Operation not permitted`; Access Guard initialized (passphrase set).
- qBittorrent GUI cannot start in this environment (no display); qbittorrent-nox not installed.
- Run IDs: searxng `storage/pipelines/20251230_005616_bdaf523d` (error Errno 1), qBittorrent `storage/pipelines/20251230_005732_7e8a954f` (missing credentials).

## Chappie Hub server

- Optional local web server to expose Chappie operations via HTTP.
- Implemented via stdlib ThreadingHTTPServer (no extra deps).
- Endpoints: /health, /status, /jobs, /pipeline/run, /email/send, /backup/run.
- Pipeline runs spawn run_chappie subprocesses; jobs/logs stored in storage/hub/.
- Auth: API token stored in settings, default bind 127.0.0.1, remote opt-in only.
- CLI entry: python scripts/chappie_hub.py (separate from run_chappie).
- Test coverage added: tests/test_hub_server.py (config + arg filter + payload redaction).
- Settings keys: hub_host, hub_port, hub_token, hub_require_token, hub_allow_remote, hub_log_requests.
- Hub client added: scripts/hub_client.py (status/jobs/run/stop) with Access Guard + network policy.
- Hub pairing added: scripts/hub_pair_device.py (request/approve/import) + settings hub_client_* + trust updates.

## Pipeline Builder

- Automatic pipeline suggestion engine (heuristic, no LLM required).
- CLI entry: python scripts/pipeline_builder.py (prints recommended + alternative plan).
- Generates CLI command + reasons/warnings; can run with --execute.
- Default includes --no-run-settings for non-interactive runs.
- Templates: pdf-diagrams, harvest-curate-teach (--template / --list-templates).
- Added template: jetson-deploy-preflight (lite, scan+manifest, default source example_input).
- Preflight checks can run before execution (optional network check).
- Resume info surfaced; auto-resume via --resume-if-pending.

## Interface Layer Manager (design draft)

Goal: run_chappie is the only entry; UI layers auto-attach/detach by context.

New files:
- chappie_core/interface_manager.py (stack controller + event router)
- chappie_core/interface_events.py (event names + payload schema)
- interfaces/layers/base.py (InterfaceLayer API)
- interfaces/layers/status_bar.py (top/bottom status bar)
- interfaces/layers/pipeline_progress.py (step + percent + ETA)
- interfaces/layers/menu.py (main menu layer, wraps existing CLI output)

Interface API (minimal):
- on_enter(ctx), on_exit(ctx), on_event(event, ctx), render(ctx) -> str, handle_input(text, ctx) -> bool

Hook points:
- scripts/run_chappie.py: create InterfaceManager after config/settings load.
- interfaces/cli.py: accept manager, call manager.render() before prompt, route input to manager first.
- workflows/data_curation_pipeline.py: add optional event callback; call from _append_event.
- scripts/run_chappie.py: publish events on mode change, pipeline start/end, fatal errors.

Fallback:
- If no TTY, manager disabled and only logs are emitted.

Token-sparing note:
- Prefer builder + verifier scripts for repeatable checks to reduce interactive cycles.

Implementation status:
- InterfaceManager + layers added (status bar + pipeline progress).
- PipelineSpec supports event_callback; DataCurationPipeline emits to callback.
- run_chappie wires InterfaceManager for cli/llm-pipeline.
- CLI renders status bar via InterfaceManager when present.
- New helper: scripts/auto_pipebuilder_verifier.py for quick module checks.
- Sidebar layer added (hardware/process/status summary).
- TaskManager added for background scripts + ctrl+c interrupt.
- Xbox-style headers (green accent) applied to status bar + start menu.
- Sidebar shows idle lava lamp animation (classic Xbox vibe).
- sync_chappie_dirs.py can emit a resume hook + capsule before backup, and can resume after sync.
- sync_after_run: CLI command schedules sync job; sidebar shows sync status.
- Unified prompt templates for booster + tool runner.
- Workflow registry script + CLI command (workflow-list).

Next UI layer goals:
- Sidebar (right column) for hardware stats, process list, status feed, and idle lava lamp.
- Status aggregator fed by interface events (pipeline_start/step_end/error).
- Input router while scripts run: stdin stays with Chappie, Ctrl+C interrupts child.

## UI design (Xbox classic)

Principles:
- Dark background + green accent, minimal text, high contrast.
- Ambient motion when idle (lava lamp), detailed telemetry only when busy.
- Sidebar is the system lens; main CLI stays focused.
- Status bar + start menu use the same green header style for consistency.

## Access Guard session mode

- access_guard_mode=session keeps the passphrase in RAM/ENV only (no disk).
- New CLI flags: --access-guard-mode session or --access-guard-session.
- Session hash/salt stored in-memory keys (_access_guard_session_*).

## Beta user tasks (draft)

- "Ich will eine gefuehrte Jetson-Deploy-Checkliste, die mir am Ende eine startfertige Deploy-Ordnerstruktur baut."
- "Ich will eine Pipeline, die nur PDFs mit Diagrammen extrahiert und die Bilder als Lern-Assets katalogisiert."
- "Ich will eine One-Click 'Harvest + Curate + Teach' Routine fuer ein Thema, mit Fortschrittsanzeige."
- "Ich will einen Fehler-Report, der haengende Pipeline-Schritte erkennt und konkrete Rettungsschritte vorschlaegt."
- "Ich will ein 'Resume Wizard', der nach einem Crash automatisch die letzte stabile Stelle fortsetzt."
- "Ich will einen Pipeline-Builder, der aus Ziel+Quellen eine fertige Konfig + CLI-Command vorschlaegt."
- "Ich will einen Preflight-Check, der Search-Provider und GPU/Tools prueft, bevor eine Pipeline startet."
- "Ich will eine Auto-Recovery, die bei Step-Fehlern den naechst-stabilen Konfig-Plan versucht."

## New feature ideas (backlog)

- (none, backlog consumed by current implementation batch)

## To-Do (current)

Non-GPU:
- Sync-after-run watcher running (PID 705054) waiting for resume to clear (pipeline PID 40614 still active).
- Add qBittorrent CLI search provider (no WebUI; evaluate `qbittorrent-nox` + CLI tooling, or `qbt` if available).
- Add qBittorrent WebUI integration when hub server work resumes.
- Add custom Chappie search engine (future, tailored scoring + sources).
- RKC Dictionary/Chappie-LLM (design): Sprach-Dictionary + RKC-Units als deterministische LLM-Alternative, Templates + Teaching-Units fuer Chappie selbst.
- Design/implement Chappie Fetcher CLI (done).
- Todo runner + pipeline_todo.json created; run with `to-do` when GPU is free.

GPU:
- Run GPU smoke checks (torch/llama/whisper) after current pipeline finishes.
- Verify pipeline steps stay GPU-first (no silent CPU fallback) for scan/transcribe/teach.
- Re-run CUDA/NVML availability check after long pipeline run completes (torch + nvidia-smi).
- Validate GPU-only settings for LLM pipeline (device=cuda, gpu_layers, max_gpu_memory_gb) and capture results.
- Run a minimal GPU transcribe test (short audio/video) to confirm whisper/TTS stack stays on GPU.

## Debug notes

- fatal_errors.jsonl shows failures:
  - refine_teaching_units.py (transformers, Qwen2.5-3B) returned exit code 1.
  - torch (pyenv 3.10.14) reports cuda_available=False; warnings about cudaGetDeviceCount error 304 + NVML init failed.
  - searxng search blocked by PermissionError (network restrictions).
  - qBittorrent search failed due to missing qb_url/qb_username/qb_password.
- qBittorrent config at ~/.config/qBittorrent/qBittorrent.conf has no WebUI section; only Session\Port/SSL ports, so qb_url is not defined yet.
- aria2c and transmission-remote are now available in PATH (Cachy/Arch install via pacman).
- On Cachy/Arch, transmission-daemon is provided by transmission-cli (no separate package name).
- Access Guard is enabled with stored hash; network tests need passphrase (CHAPPIE_ACCESS_PASS or --access-pass).
- Fetcher network test failed: DuckDuckGo search -> DNS error (Temporary failure in name resolution). Run id: 20251230_083817_2ba12c6f.
- Fetcher runs with DuckDuckGo + downloads:
  - 20251230_085346_34f75d83 (aria2c): 5 errors from DDG ad/tracker URLs (duckduckgo.com/y.js -> 400), one unescaped space in a URL, two 403s.
  - 20251230_085428_3d09659a (transmission): 3 errors (unescaped space URL + 2x 403).
  - Likely fixes: filter ad/tracker URLs in DDG parsing and sanitize/percent-encode URLs before download; 403s may need UA/headers or allowlist.
- Fixes implemented: sanitize URLs (http/https only, block localhost/private IPs), filter DDG ad/tracker URLs, treat HTTP 403 as skipped (with UA headers).
- Fetcher runs after fixes:
  - 20251230_090904_224fae9a (transmission): 10 queued/10 downloaded, 0 errors, no DDG ad URLs in search results.
  - 20251230_090932_1e742538 (aria2c): 10 queued, 4 downloaded, 6 skipped due to max_bytes/content_too_large (expected with 256 KB cap), 0 errors, no DDG ad URLs.
- Transmission-daemon log shows port 51413/9091 already in use; indicates another daemon instance is running or ports need changing.
- Network-Policy eingefuehrt: zentrale URL-Pruefung (Schemes/Hosts/Ports/Localhost), Security-Events in storage/logs/security_events.jsonl.
- Log-Router eingefuehrt: human_summary.log (Kurz-Events) + security_events.jsonl (Security).
- Cache-Bridge-Modus fuer HTTP-Downloads: bei aktivem Cache kann trotz max_bytes voll heruntergeladen werden und lokal schnell weiterverarbeitet werden.
- Chappie-Link (Design): lokales CA-Zertifikat + mTLS/Pinning fuer Chappie-zu-Chappie Verbindung (Access Guard verwaltet Keys/Certs).
- Draft: Access-Guard CA (AG-CA) mit Rollen/Scopes/TTL, Policy-Monitoring + Trust-Score, automatische Revocation bei Regelverstoessen, Modul-Hash-Attestation (RAM-Kapsel als Restore).
- AG-CA Basis integriert (Issue/Verify/Revoke + Trust-Score + Security-Events), CLI via run_chappie mode access-guard-ca.
- Integrity-Check integriert (Hash-Ledger + optionaler Restore-Callback).

## Design principles (ongoing)

- "Mache Chappies Schwaechen zu Staerken und es wird unbesiegbar!"
- "So viel wie moeglich mit so wenig wie moeglich" (neues Motto: minimaler Overhead, maximaler Nutzen).
- Wenn ein Tool fehlt, lieber ein schlankes, passgenaues Modul bauen (Wrapper um stabile Tools),
  statt komplexe Fremdtools voll zu integrieren. Das spart Debugzeit, reduziert Overhead und beschleunigt Entwicklung.
 - Netzwerk-Sicherheit: zentralisierte Network-Policy (Scheme/Host/Port/Localhost/Allowlist) und klare Logs fuer Security-Events.
- Access Guard derived: Passphrase = Manifest-Fingerprint + device_id + CA-Epoch; MD5 nur als schneller Fingerprint; Rekey via Policy/ENV.

From `final_plan.md` (open):
- Continue downloads batches (skip-processed, OCR tessdata).
- Jetson NVMe sync + teaching-units back-transfer.

Done (non-GPU):
- Backup dir fallback for sync script (uses `storage/backups/` when needed).
- RAM capsule fallback to `storage/capsules_ram/`.
- Sync-after-run hook (session_state + TaskManager command + sidebar status).
- Unified prompt layout (booster + tool runner templates).
- Workflow registry + CLI entry (workflow-list).
- Onboarding flow + start menu entry.
- Sync wait checks target resume state first to avoid chappie/chappie-work mismatch.
- Set search_provider default to duckduckgo in storage/settings.json; run_chappie now uses settings default when search terms exist.
- Added download backend module (aria2c/transmission) + pipeline integration; download backend defaults + preflight checks.
- Added `scripts/chappie_fetch.py` (search + download wrapper) + transmission CLI options for pipeline.
- Fetcher smoke run (no network): run_id 20251230_083110_50747738 (download_manifest created).
- Added transfer supervisor stub (job registry + events) for future background transfers.

## Design draft (non-GPU tasks)

scripts/
- sync_chappie_dirs.py: preflight checks (writable backup dir, /dev/shm access), fallback paths, and explicit "sync-after-run" mode.
- run_chappie.py: optional hook to mark "sync_after_run" in session_state when pipeline starts.

chappie_core/
- session_state.py: add sync hook entry (e.g. {"pending": true, "target": "...", "flags": [...] }).
- recovery.py: reuse CapsuleStore for disk capsule; allow RAM capsule path injection.
- task_manager.py: add a minimal watcher helper to run sync after pipeline completes.

interfaces/
- sidebar.py: surface "sync pending/running" status from session_state or task manager.

storage/
- storage/backups/ (project-local fallback for sync backups).
- storage/capsules_ram/ (RAM-capsule fallback when /dev/shm is not writable).

## Design sketch: qBittorrent CLI vs alternatives (no WebUI now)

Goals:
- No GUI/WebUI required (for now).
- Works with current pipeline (search -> results -> download).
- Minimal credentials; Access Guard still gates internet.

Options:
- Option A: aria2c (CLI)
  - Pros: no daemon required, no auth, simple CLI, supports magnet links.
  - Cons: no search, limited queue/labels; relies on trackers/DHT.
  - Fit: Use DuckDuckGo search to find magnet URLs, then aria2c for download step.
- Option B: transmission-daemon + transmission-remote
  - Pros: mature daemon, CLI control, queue/status, can allow localhost without auth.
  - Cons: no search; needs RPC config.
  - Fit: Same as A but better queue management.
- Option C: qBittorrent-nox + WebAPI (future)
  - Pros: search plugins, categories, aligns with existing qbittorrent code.
  - Cons: needs WebUI auth; postponed until hub-server phase.

Likely phase order:
- Phase 1: DuckDuckGo search + aria2c/transmission download.
- Phase 2: qBittorrent-nox WebAPI (full qBittorrent search + plugins).

## Design sketch: Chappie Fetcher (custom unified tool)

Idea:
- Build a thin "software from one piece" wrapper around search + download that hides
  backend differences but keeps real downloads delegated to proven tools.

Core goals:
- One CLI for pipeline (search + download + manifest + status).
- Pluggable backends (aria2c, transmission, later libtorrent).
- Deterministic manifests + resume support.

Architecture:
- chappie_core/download_backends.py
  - Base class: DownloadBackend (enqueue, status, wait, verify).
  - Aria2Backend (execs aria2c).
  - TransmissionBackend (execs transmission-remote).
  - LibtorrentBackend (future, optional).
- scripts/chappie_fetch.py
  - Inputs: search_terms, search_provider (duckduckgo), download_dir, max_bytes.
  - Outputs: download_manifest.json, fetch_events.jsonl.
- workflows/data_curation_pipeline.py
  - Replace _enqueue_torrent with backend dispatcher.
  - Add spec.download_backend (default "aria2c") and spec.download_wait.

Phased delivery:
- Phase A: wrapper + aria2c backend + DuckDuckGo search.
- Phase B: add transmission backend + queue/status.
- Phase C: optional libtorrent backend if build pipeline is stable.

## Design sketch: Chappie Transfer Supervisor (Phase 3)

Ziel:
- Einheitliche Steuerung fuer Torrent-Jobs (queue, seeding, upload-limit, resume).
- Minimaler Overhead, keine eigene Torrent-Engine (Wrapper ueber aria2c/transmission).

Core Ideen:
- TransferJob (id, source, backend, status, started_at, seed_policy).
- SeedPolicy (enabled, ratio, time_min, upload_kbps).
- Supervisor verwaltet Job-Liste + schreibt fetch_events.jsonl.
- Optional: background runner fuer "no-wait" Jobs (polling mit geringer Last).

Schnittstellen:
- chappie_core/transfer_supervisor.py (Stub + Policies).
- Pipeline nutzt Supervisor, wenn download_wait=False.
- Chappie CLI zeigt "Transfers" in Sidebar/Statusbar.

## Draft: Access Guard passphrase v2
- Used scripts/filter_by_keywords.py on README/LEARN_BOOK/CHAPPIE_PROJEKT_DOKUMENTATION to map access_guard + llm + pipeline mentions.
- Proposal: derive persistent passphrase from project manifest hash + device_id + CA epoch; use HMAC with SHA-256/BLAKE3; keep MD5 only as quick-change fingerprint.
- Cert embeds old+new fingerprints for lineage; AG-CA revokes on policy violations; fallback to session-only access if mismatch.

## Draft: LLM-function pipeline (deterministic/hybrid)
- New llm_interface layer stitches small pipes: sanitize -> intent -> RKC retrieve -> memory summary -> template render -> postprocess -> log.
- RKC dictionary pipeline builds word-level entries; teaching_units builder for Chappie + LLM; gated by Access Guard scopes.
- Template-only mode is default when FrontendLLM is off; network calls are opt-in and policy-checked.

## Settings sync (AG-CA + integrity)
- AG-CA scopes include network.* + pipeline.*; allowed_roles device/service/session/task.
- Integrity restore dir defaults to storage/capsules_ram/modules; integrity modules list expanded.

## Glossary (compact)

Paths:
- storage/errors/fatal_errors.jsonl (fatal events)
- storage/recovery_state.json (recovery counters)
- storage/capsules/capsule_<id>.json (config capsule)
- storage/pipelines/<run_id>/pipeline_events.jsonl (step events)
- storage/workflows/<run_id>/workflow_events.jsonl (workflow step events)
- storage/logs/human_summary.log (human-readable pipeline summary)
- storage/logs/security_events.jsonl (security/network policy events)
- storage/todo/pipeline_todo.json (todo plan for pipeline runner)
- storage/todo/todo_events.jsonl (todo run events)
- storage/todo/logs/ (todo task logs)
- CONTEXT_CAPSULE.md (condensed project context snapshot)
- storage/access_guard/certs.jsonl (AG-CA issued certs)
- storage/access_guard/revoked.jsonl (AG-CA revoked certs)
- storage/access_guard/trust_scores.json (AG-CA trust scores)
- storage/pipelines/<run_id>/pdf_images/ (default extracted PDF images)
- storage/locks/*.lock (resource locks for parallel runs)
- storage/hub/jobs/*.json (hub job state)
- storage/hub/jobs_events.jsonl (hub job events)
- storage/hub/logs/job_<id>.log (hub job logs)
- storage/llm/knowledge_base.jsonl (deterministic LLM knowledge base)
- storage/llm/chappie_docs_units.jsonl (teaching units built from Chappie docs)
- storage/llm/chappie_training_units.jsonl (teaching units from docs + help + assistants + ideas)
- storage/llm/chappie_code_units.jsonl (teaching units from code folders)
- storage/llm/knowledge_base_code.jsonl (code-only knowledge base layer)

Modules:
- chappie_core/error_reporting.py (ErrorReporter, ErrorContext, ErrorPolicy)
- chappie_core/recovery.py (RecoveryManager, CoreCapsule, CapsuleStore)
- chappie_core/benchmark.py (BenchmarkRunner, BenchmarkRecommendation)
- chappie_core/access_guard.py (passphrase guard for internet features)
- chappie_core/access_guard_ca.py (AG-CA: cert issuance + policy monitoring)
- chappie_core/module_integrity.py (module hash ledger + verification)
- chappie_core/llm_interface.py (deterministic LLM interface pipeline)
- chappie_core/llm_knowledge_base.py (knowledge base loader + search)
- chappie_core/network_policy.py (global URL policy + security logging)
- chappie_core/log_router.py (human summary + security logs)
- chappie_core/lock_registry.py (file locks for parallel runs)
- chappie_core/hub_server.py (optional HTTP hub server)
- chappie_core/pipeline_builder.py (pipeline plan suggestions)
- chappie_core/pipeline_preflight.py (pipeline preflight checks)
- chappie_core/download_backends.py (CLI download backends: aria2c/transmission)
- scripts/chappie_fetch.py (search + download wrapper)
- scripts/chappie_todo.py (todo runner for pipeline tasks)
- scripts/chappie_llm_train.py (builds knowledge base for llm_interface)
- chappie_core/transfer_supervisor.py (transfer job registry + events)
- chappie_core/interface_manager.py (UI layer stack manager)
- chappie_core/interface_events.py (interface event IDs)
- chappie_core/task_manager.py (background task manager)
- interfaces/ui_theme.py (ANSI colors, spinner, progress bars)
- interfaces/prompt_templates.py (shared LLM prompt layouts)
- interfaces/layers/status_bar.py (status bar layer)
- interfaces/layers/pipeline_progress.py (pipeline progress layer)
- interfaces/layers/sidebar.py (sidebar layer)
- scripts/run_chappie.py (live status, access guard, pipeline entrypoint)
- scripts/transcribe_media.py (pdf images + placeholders)
- scripts/filter_by_keywords.py (keyword allow/deny filter)
- scripts/test_data_curator.py (offline syntax check)
- scripts/pipeline_builder.py (pipeline builder CLI)
- scripts/auto_pipebuilder_verifier.py (quick module checks for pipeline plans)
- scripts/sync_chappie_dirs.py (backup + refresh chappie from chappie-work)
- scripts/workflow_registry.py (lists workflow YAML options)
- CLI shortcut: pipe-verify / pipeline-verify (runs auto_pipebuilder_verifier).

Search providers:
- searxng (local SearxNG), duckduckgo/openweb (public HTML search),
  qbittorrent (torrent search via WebUI), qbittorrent-cli (CLI provider).
Download backends:
- aria2c (blocking magnet download), transmission-remote (queue via RPC).

CLI letters:
- A analyze prompt
- B workflow runner
- C pipeline shortcut
- D memory stats/query
- E artifacts list
- F assistant wizard
- G builder
- H settings
- I/M mistral copilot
- J docs
- K boost
- L LLM front
- P preset
- R harvest wizard

Updates (2025-12-30):
- Access Guard CA enforcement added to Hub server (cert in X-Chappie-Cert or access_cert JSON).
- Hub jobs now forward CHAPPIE_ACCESS_CERT to pipeline subprocesses.
- Network policy profiles added (custom/open-web/local-only/locked) + CLI editor.
- LLM interface KB profiles added (docs/code/custom) with context overrides (kb_profile/kb_path).
- Per-step benchmark overrides now applied in data_curation_pipeline (event: benchmark_apply).
- Sidebar shows pipeline step/run info during active runs.
- Added GPU test tasks to todo plan (gpu-smoke-transcribe, gpu-full-pipeline).

CLI letters (update):
- T todo runner

Updates (2025-12-30, Phase 2 follow-up):
- Hub Access Guard CA smoke test attempted via local subprocess + HTTP request.
  - Hub subprocess failed: ModuleNotFoundError (chappie_core missing). Fix: set PYTHONPATH when spawning hub.
  - Socket creation from Python blocked: "Operation not permitted" (likely environment restriction). Local HTTP tests skipped for now.
- LLM interface smoke test (docs KB) succeeded; Knowledge hits displayed.
  - Torch CUDA warnings: cudaGetDeviceCount error + NVML init failed; diagnostics reported GPU not detected.

Questions to ask later:
- Is Python socket usage restricted on this host (security policy)? If yes, how should we run Hub tests?
- When running hub subprocess, should we always set PYTHONPATH to project root?
- GPU warnings in LLM interface: expected while GPU is busy, or needs torch/cuda config check?
- Hub CLI now injects project root into PYTHONPATH to avoid ModuleNotFound when started outside repo (scripts/chappie_hub.py).
- Hub test cert issued: cert_id=9dda3fce-c235-4467-80f6-e7c83ddbb149, role=service, allowed_port=8855 (storage/access_guard/certs.jsonl).
- Added training adapter (engine registry + training plan) and pipeline uses it when no script is specified (chappie_core/training_adapter.py, workflows/data_curation_pipeline.py).
- New pipeline default: train_engine=auto (settings + CLI menus updated).
- run_chappie now supports --pipeline-train-engine and shows it in summary.
- Refreshed code-layer KB: rebuilt storage/llm/chappie_code_units.jsonl and storage/llm/knowledge_base_code.jsonl after training adapter changes.
- training_adapter smoke import: build_training_plan(engine=stub) succeeded.
- Rebuilt docs KB: storage/llm/chappie_training_units.jsonl -> storage/llm/knowledge_base.jsonl (313 entries).
- LLM interface KB profile test via code context succeeded; knowledge hits from training_adapter/settings_store shown.
- Hub smoke test rerun failed: socket PermissionError when binding HubHTTPServer (see storage/hub/logs/hub_smoke.log).
- GPU todo tasks enabled: gpu-smoke-transcribe + gpu-full-pipeline (storage/todo/pipeline_todo.json).

Open questions to ask later:
- Socket PermissionError persists (even local 127.0.0.1). Is there a system policy or sandbox blocking sockets? Should we run hub tests directly on the laptop shell instead of this environment?
- GPU tasks need paths: CHAPPIE_GPU_SMOKE_MEDIA or PATH_TO_DATA to avoid failures.

Run notes (2025-12-30):
- Hub start test still fails: PermissionError when creating sockets (storage/hub/logs/hub_manual.log). Needs real host shell.
- Todo run completed with --max-parallel 1; max_parallel in plan set to 1 to avoid infinite loop.
- gpu-smoke-transcribe skipped (no CHAPPIE_GPU_SMOKE_MEDIA).
- gpu-full-pipeline ran on example_input + train_engine=stub; failed during custom-llm-lab extract_content.py due to multiprocessing SemLock PermissionError (environment restriction).
- GPU not detected in this environment (torch/NVML warnings), so CUDA tests need real host.

Questions for later:
- Can we run hub server and multiprocessing on the host shell (not this restricted environment)?
- Provide a GPU media file path for smoke test, and confirm real dataset path for full pipeline.
- Fixed resume spec serialization: drop event_callback/network_policy in _serialize_pipeline_spec to avoid JSON error (scripts/run_chappie.py).
- Todo GPU full pipeline now uses example_input + --pipeline-train-engine stub (placeholder until real dataset/engine set).

Updates (2025-12-30, Hub + Todo runner):
- Hub server now catches bind failures and logs a security event; prints a clean message when sockets are blocked.
- Todo runner can skip GPU tasks when GPU is busy (settings: todo_skip_gpu_if_busy, todo_gpu_busy_threshold).

Run notes (2025-12-30, Hub + Todo runner):
- Hub start: "[Hub] Socket bind blocked by system policy; hub server not started." (still blocked here).
- Todo run with --max-parallel 2 --skip-gpu: skipped GPU tasks (harvest-curate-teach, gpu-smoke, gpu-full); completed non-GPU tickets and jetson-preflight-lite.

Run notes (2025-12-30, Hub + Todo runner #2):
- Enabled auto-skip for busy GPU in storage/settings.json (todo_skip_gpu_if_busy=true, threshold=70).
- Hub start still blocked by system policy.
- Todo run with --max-parallel 2 --skip-gpu-if-busy completed all tasks, including GPU tasks (no busy skip triggered). Logs in storage/todo/logs.

Run notes (2025-12-30, Hub + Todo runner #3):
- Set todo_gpu_busy_threshold=1 (auto-skip on very low GPU usage).
- Hub start still blocked by system policy.
- GPU smoke task skipped: missing --gpu-smoke-media or CHAPPIE_GPU_SMOKE_MEDIA.
- GPU full pipeline log shows torch CUDA/NVML warnings and a fatal error in custom-llm-lab extract_content.py (multiprocessing SemLock PermissionError).

Run notes (2025-12-30, Hub + Todo runner #4 + GPU smoke):
- Todo run with --max-parallel 2 --skip-gpu skipped all GPU tasks as requested; non-GPU tasks completed.
- Hub start still blocked by system policy.
- Created storage/tmp/gpu_smoke.wav (1s silence) for smoke test.
- GPU smoke test failed: faster-whisper CUDA error "OS call failed or operation not supported on this OS".

Run notes (2025-12-30, Hub + GPU diagnostics #5):
- GPU smoke test (storage/tmp/gpu_smoke.wav) still fails with CUDA OS call failed / operation not supported.
- Diagnostics show CUDA/NVML warnings and report "GPU not detected".
- Hub start still blocked by system policy (socket bind).

Run notes (2025-12-30, Hub policy check):
- scripts/hub_policy_check.py -> storage/hub/policy_report.json
- Bind check failed: [Errno 1] Operation not permitted.
- Firewall status calls blocked (systemctl bus access denied), so OS-level policy is likely restricting sockets.

Policy notes (2025-12-30):
- Access Guard config: persistent + derived passphrase; AG-CA enabled with trust_min_issue=0.4, role TTLs (device 90d, service 24h, session 2h, task 30m), default scopes include network.*, pipeline.*, hub.*.
- Network policy (profile=custom): HTTPS allowed, HTTP blocked, localhost allowed, private networks blocked.
- security_events.jsonl shows access_guard_fingerprint_changed + access_guard_local_only triggered after integrity mismatches (expected after code edits); local-only mode can be cleared via rekey.
- Hub bind failures logged as hub_bind_failed with PermissionError (OS-level policy, not Chappie config).

Security events summary (2025-12-30):
- Total events: 179 (first: 12:14:35Z, last: 16:04:50Z).
- Most frequent: integrity_mismatch (93), cert_issued (28), access_guard_fingerprint_changed (24), access_guard_local_only (23).
- Hub failures: hub_bind_failed (6) with PermissionError on 127.0.0.1:8844.
- Revocations: cert_revoked (2), reason: host_violation during network.search.
- cert_violation (2) recorded; no cert_denied entries in this sample.

Hub host-shell test plan (CachyOS):
- Verify OS-level socket policy: `python - <<'PY'\nimport socket\ns=socket.socket();s.bind(('127.0.0.1',8844));print('ok');s.close()\nPY`
- Check port usage: `ss -lntp | rg ':8844'` (or `ss -lntp` if rg missing).
- Check firewall status: `systemctl status nftables` or `ufw status` (whichever is installed).
- If firewall blocks, allow localhost-only on 8844 and retry hub start.
- Start hub: `python scripts/chappie_hub.py --hub-host 127.0.0.1 --hub-port 8844`

Run notes (2025-12-30, Access Guard rekey):
- Set access_guard_allow_rekey=true and ran ensure_access_guard with CHAPPIE_ACCESS_REKEY=1.
- Fingerprint updated; local-only flag cleared in settings.
- Hub bind still blocked by system policy (needs host shell / OS policy change).

Jetson deploy draft (2025-12-30):
- Focus (non-optional, non-GPU): A1 Pipeline Reliability, A2 Security Gates, A3 Observability, A4 KB Interface, A7 UI/UX.
- Webserver remains optional; hub issues are OS-level and deferred until after Jetson deploy.
- New deploy tools (draft layer):
  - chappie_core/jetson_deploy.py (plan builder).
  - scripts/jetson_deploy.py (rsync/ssh wrapper).
  - scripts/hub_policy_check.py (socket/firewall hint report).
- Deploy modes:
  - deploy: code sync + optional storage/llm/models.
  - pull-units: fetch training_ready_units.jsonl only.
  - pull-logs: fetch storage/logs.
- Defaults: storage sync is separate from code sync (storage excluded in code sync).
- Todo plan seeded with disabled Jetson tasks (deploy plan + pull units/logs + hub policy check).

Jetson deploy draft (2025-12-30, update):
- storage/settings.json now contains jetson_* keys (host/user still empty) + default jetson_sync_excludes list.
- Draft plans written (missing host/user warnings expected):
  - storage/jetson/deploy_plan.json
  - storage/jetson/pull_units_plan.json
  - storage/jetson/pull_logs_plan.json
- Todo plan: enabled hub-policy-check + jetson deploy/pull tasks; GPU tasks disabled for now.

Todo expansion (2025-12-30):
- Added pipebuilder planning tasks (template list, jetson preflight plan, harvest/local/pdf/chatlog plans).
- Added workflow registry + workflow validate-only tasks.
- Added training adapter list + A5.2/A5.3 placeholders.
- Added GPU task stubs (whisper smoke, batch transcribe, unsloth train, real-data pipeline).
- Added Jetson deploy execute/pull execute tasks (disabled until host/user set).

Run notes (2025-12-30, Pipeline reliability update):
- DataCurationPipeline now writes pipeline_status.json (current step/status/state) and checkpoints the manifest after each step change.
- pipeline_summary.json includes state/error info and is also written on failure.
- run_chappie auto-resumes when --pipeline-run-id points to an existing manifest (disable with --pipeline-no-auto-resume).
- resume entry now stores auto_resume flag; pipeline stats include resume_auto when triggered.

Todo update (2025-12-30):
- Added non-GPU pipeline smoke tasks to validate auto-resume + status files (disabled by default).

Run notes (2025-12-30, Todo runner non-GPU):
- Enabled and executed pipeline smoke tasks (scan+manifest + no-auto-resume). Workspace: storage/pipelines/smoke_non_gpu (summary/status present).
- Added and executed Jetson deploy plan variants:
  - storage/jetson/deploy_plan.json (default),
  - storage/jetson/deploy_plan_minimal.json (code-only),
  - storage/jetson/deploy_plan_models.json (includes models).
- Todo run: python scripts/chappie_todo.py --max-parallel 2 --skip-gpu (failures=0).

Pipeline smoke evaluation (2025-12-30):
- pipeline_summary.json: state=completed, resume.auto=true after auto-resume check; steps skipped due to resume_outputs_present.
- pipeline_status.json: state completed, steps_requested=scan+manifest; OK.
- Observation: lock list still includes "gpu" even for scan+manifest-only runs (likely due to pipeline defaults enabling GPU features). Consider updating GPU-lock gating to check actual steps.
- Auto-resume run triggered torch CUDA warning on this host; likely from GPU availability check. Track as non-blocking unless it affects non-GPU runs.

Todo update (2025-12-30, Jetson preflight tasks):
- Added non-GPU Jetson preflight checks + plan writes (settings check, tools check, pull-units/logs plan JSON).

Run notes (2025-12-30, Todo runner non-GPU #2):
- Re-ran todo with --max-parallel 2 --skip-gpu to execute new Jetson preflight tasks (failures=0).
- Jetson plan JSONs refreshed: storage/jetson/deploy_plan*.json, storage/jetson/pull_units_plan.json, storage/jetson/pull_logs_plan.json.
- Jetson settings check: missing jetson_host + jetson_user; target root is /home/chappie/chappie.
- Jetson tools check: rsync + ssh available.

Run note (2025-12-30, auto-resume smoke):
- Auto-resume run emitted torch CUDA warning (cudaGetDeviceCount error 304) even on non-GPU steps; consider narrowing GPU checks to avoid noisy warnings.

Run notes (2025-12-30, GPU lock + download cap):
- GPU lock now only acquired when requested steps actually include GPU steps (transcribe/teach), not just when defaults enable GPU.
- download_max_bytes supports 0 = unlimited (affects HTTP downloads and search scoring heuristics).
- storage/settings.json updated: pipeline_defaults.download_max_bytes = 0 (no cap).

Todo (2025-12-30):
- Set real values for jetson_host and jetson_user in storage/settings.json before Jetson deploy.

Run notes (2025-12-30, stop long pipeline):
- Terminated long-running pipeline (PID 40614) with SIGTERM after SIGINT did not stop it.
- pipeline_defaults.download_max_bytes set to 0 (unlimited) for the next run.
- jetson_host/jetson_user set to placeholders (JETSON_HOST/JETSON_USER) for later replacement.
 - Stopped remaining teaching_unit_extractor.py workers (PIDs 38429, 41312) to fully end the run.
 - Stopped sync_chappie_dirs backup watcher (PID 705054) to end all Chappie processes.

Run notes (2025-12-30, GPU smoke test):
- Ran test_suite GPU smoke with storage/tmp/gpu_smoke.wav.
- Failed: faster-whisper CUDA error "OS call failed or operation not supported on this OS".
- Retest with whisper engine failed: torch cudaGetDeviceCount error + torch.cuda.is_available() false during CUDA deserialization.

Run notes (2025-12-30, Todo runner non-GPU #3):
- Re-ran todo with --max-parallel 2 --skip-gpu after GPU smoke test (failures=0).

GPU diagnostics (2025-12-30):
- nvidia-smi: NVML init failed (Unknown Error).
- Kernel modules loaded: nvidia/nvidia_uvm/nvidia_modeset present; /dev/nvidia* nodes exist and are world-writable.
- Driver version: 590.48.01 (nvidia-utils matches kernel module).
- CUDA toolkit: 13.1 installed; torch build: 2.9.1+cu128 (CUDA 12.8 runtime).
- torch.cuda.is_available = False; ctranslate2/whisper fail with CUDA OS call failed.
- Likely driver/runtime mismatch or NVML failure; may require driver reload or reboot to restore CUDA visibility.

Docs update (2025-12-30):
- Added CHAPPIE_LOGIC.md (short + detailed architecture and module interaction).
- README.md, final_plan.md, BENUTZER_DOKUMENTATION.md, ENTWICKLER_DOKUMENTATION.md, CHAPPIE_PROJEKT_DOKUMENTATION.md updated with new pipeline status/resume/download cap notes.

Jetson settings (2025-12-30):
- storage/settings.json updated: jetson_host=192.168.89.36, jetson_user=jetson.
- SSH still failing on LAN; likely sshd/firewall or WLAN client isolation to check.

Frontend LLM disable (2025-12-30):
- Added setting llm_front_enabled=false and auto_start_llm_front=false as defaults.
- CLI now gates LLM front with a policy message; presets also keep it off.
- Help text updated to reflect the disabled status.

Filesystem note (2025-12-30):
- Earlier: /home/christoph and /home/christoph/Dokumente reported "permission denied" for writes.
- User later reported touch /home/christoph/Dokumente/chappie/.write_test succeeded.
- Before USB deploy, re-check that chappie-work -> chappie sync is writable.

Session wrap draft (end of session):
- Stop all running Chappie jobs (pipelines, todo runner, background tasks).
- Confirm Access Guard state + network policy are consistent (no local-only flag).
- Sync project folders if needed (chappie-work -> chappie) and verify write perms.
- Update docs (README, final_plan, CHAPPIE_LOGIC, LEARN_BOOK) with latest status.
- Export/confirm todo plan (storage/todo/pipeline_todo.json) and log paths.

Restart prompt draft for new Codex CLI:
```
Role: You are Codex acting as Edge-AI project lead for Chappie.
Goal: Prepare Jetson Orin Nano deploy, keep GPU-first behavior, and harden security.
Root: /home/christoph/Dokumente/chappie-work (work copy). chappie/ may be the deploy copy.
Do first: scan top-level folders, read README.md, CHAPPIE_LOGIC.md, final_plan.md, LEARN_BOOK.md.
Architecture: layered (interfaces, orchestration, pipeline, knowledge, security, recovery, storage).
Key modules: Access Guard + AG-CA, network_policy, log_router, pipeline_builder/preflight, DataCurationPipeline.
Pipelines: lite/full, resumable, status files (pipeline_manifest/status/summary).
LLM: deterministic interface + KB (storage/llm/knowledge_base*.jsonl).
Frontend LLM: disabled by policy (llm_front_enabled=false).
Access Guard: persistent derived passphrase, AG-CA certs with TTL/trust.
Known blockers: none; GPU tests can fail if a pipeline already uses the GPU.
Deploy: GitHub install confirmed; USB deploy deferred; Jetson install planned locally (no SSH).
Todo: storage/todo/pipeline_todo.json (max-performance, GPU tasks optional).
Dont: run GPU tests while pipeline is active; no autonomous external actions.
Next: review final_plan weekly todo (9-12) and run pipeline on /home/christoph/Downloads/Pipeline_full.
```

Doc update note (2025-12-30):
- README now includes a "New contributor map" section and USB deploy TODO.
- final_plan offen-Liste includes USB deploy sync + local transport.
- Benutzer-Dokumentation now includes Einsteiger-Karte (60 Minuten) with folder map and first steps.
- README now includes "Chappie in 10 bullets" and a quick glossary.
- Benutzer-Dokumentation now includes a 12-teiliger IT-Kurs (Anfaenger bis Profi).
- Kurs-Entwuerfe erstellt: kurs_chappie/teil_01..teil_12 (Entwurf) + help/kurs_chappie/*.
- Kurs-Teile finalisiert: kurs_chappie/teil_01..teil_12 (final) + help/kurs_chappie/* (final stubs).
- Kurs-Teile umbenannt: kurs_chappie/teil_01..teil_12 (ohne _entwurf) und Mini-Uebungen + Loesungswege ergaenzt.
- Neuer Kurs Teil 2 (Advanced): kurs_chappie_advanced/teil_13..teil_24 + help/kurs_chappie_advanced/*.
- Kurs-Index + Trainer-Checklisten erstellt: kurs_chappie/INDEX.md + TEACHER_CHECKLIST.md, kurs_chappie_advanced/INDEX.md + TEACHER_CHECKLIST.md.
- Vollkurs erstellt: kurs_chappie_complete/teil_01..teil_05 + INDEX + help/kurs_chappie_complete/*.
- Teil 05 Checkliste erstellt: kurs_chappie_complete/teil_05_checklist.md (Checkboxen pro CHAPPIE_INVENTORY Datei).
- Neues Tool: scripts/symbol_index.py (Symbol-Index aus CHAPPIE_INVENTORY), help/scripts/symbol_index.py.md.
- Symbol-Index Output erzeugt: storage/artifacts/symbol_index.md.
- Neuer Praxis-Kurs: kurs_chappie_projects/teil_01..teil_06 + INDEX + help/kurs_chappie_projects/*.
- Praxis-Kurs erweitert: alle 6 Teile mit Beispiel-Output + Checkliste.

Session handoff (2026-01-04):
- Current long run: pipeline run_id 20260104_105109_7cdda8e5 (40GB from Downloads).
- pdf_images fix: now prefers per-page renders via pdftoppm to avoid line-image explosion.
  To apply to existing run, re-run transcribe:
  python scripts/run_chappie.py --mode llm-pipeline --pipeline-run-id 20260104_105109_7cdda8e5 --pipeline-resume --pipeline-step transcribe
- JSONL outputs: extract/chunk/dedup support per-file outputs; extract splits long records (default 10k chars).
- merge: transcribed per-file outputs append into extracted per-file files.
- New run: 20260104_111406_82eb2463 stopped at transcribe (keyboard_interrupt). Resume:
  python scripts/run_chappie.py --mode llm-pipeline --pipeline-run-id 20260104_111406_82eb2463 --pipeline-resume --pipeline-step transcribe
- ffmpeg exit 183 on some mp4s = corrupted file (moov atom missing). Check with:
  ffprobe -v error -select_streams a:0 -show_streams -of json <file>
- Remaining gaps tracked in final_plan.md (Kurz-ToDo 9-12).

Performance brainstorm (2026-01-04):
- Separate CPU/GPU stages with queues; overlap transcribe (GPU) with extract/chunk/dedup (CPU).
- Prefer pdftotext for text PDFs; OCR only when needed. Per-page images only (pdftoppm).
- Replace JSONL hot paths with Arrow/Parquet or mmap + orjson; reduce serialization overhead.
- Use per-file outputs + merge-on-demand (done for transcribe/extract/chunk/dedup).
- Cache + content hashes to skip unchanged sources; store lineage in dataset_version.
- Consider Rust/C++ for heavy text chunk/dedup hashing (Shingles/Jaccard).

Session handoff (2026-01-11):
- CUDA/NVML error is resolved; GPU tests can fail if a pipeline is already using the GPU.
- GitHub deploy works; USB deploy deferred. Jetson install is planned locally with a screen (no SSH).
- Standard start is now `python scripts/run_chappie_tmux.py -- --mode cli` (sidecar enabled).
- Bootstrap installer available: `python scripts/bootstrap_chappie.py` (system deps + venv + pip).
- Fast-Transcribe deny keywords are now empty by default; adult-content filters removed by default.
- Input data for full pipeline is now curated in `/home/christoph/Downloads/Pipeline_full`.
- Remaining weekly todo: items 9-12 in final_plan.md; watchouts: Access Guard re-audit + custom-llm-lab path parameterization.
