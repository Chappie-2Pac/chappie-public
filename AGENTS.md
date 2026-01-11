# Chappie Codex Guide

## Project summary
Chappie is a layered, GPU-first orchestration system for LLM data pipelines, workflows,
and deterministic LLM interface flows. It is non-autonomous by design and gates
network actions through Access Guard.

## Primary entrypoints
- CLI / main: scripts/run_chappie.py
- Pipeline core: workflows/data_curation_pipeline.py
- Security gate: chappie_core/access_guard.py
- Settings defaults: chappie_core/settings_store.py
- Jetson deploy helper: scripts/jetson_deploy.py

## Repo map (high level)
- chappie_core/: core services (access guard, settings, pipeline builder, recovery)
- interfaces/: CLI + UI layers (menus, status, help content)
- workflows/: pipeline + YAML workflow engine
- scripts/: entrypoints and utilities
- memory/: STM/MTM/LTM and persistence
- reasoning/: planning, verification, RKC logic
- custom-llm-lab/: external data curator (full pipeline only)
- tests/: pytest suite

## Safety and policy
- Keep the system non-autonomous: no network actions without explicit user intent.
- Preserve GPU-first behavior (no silent CPU fallback).
- If core modules change, Access Guard may require a rekey on next run.

## Runtime data and large artifacts
- storage/ is runtime-only and not versioned.
- Models, weights, caches, and generated datasets must stay out of Git.
- Example configs live as storage/*.example.json.

## Common commands
- python scripts/run_chappie_tmux.py -- --mode cli
- python scripts/run_chappie.py --mode cli
- python scripts/run_chappie.py --mode workflow
- python scripts/run_chappie.py --mode llm-pipeline --pipeline-source data/ --pipeline-auto-verify
- python scripts/diagnostics.py

## Onboarding quickstart (3 commands)
- python scripts/bootstrap_chappie.py
- source .venv/bin/activate
- python scripts/diagnostics.py

## Docs map (read order)
- README.md (overview + main modes + examples)
- CHAPPIE_LOGIC.md (architecture + pipeline logic)
- BENUTZER_DOKUMENTATION.md (user flows)
- ENTWICKLER_DOKUMENTATION.md (dev internals)
- final_plan.md (roadmap + phase state)
- Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md (user priorities)
- CONTEXT_CAPSULE.md / STATUS_AUDIT.md (latest snapshot + audit)

## Large run checklist
- Confirm free disk space; pipelines write to storage/pipelines/<run_id>/
- Use --performance-preset max-performance for large media runs
- Keep denylist up to date (scripts/build_media_denylist.py)
- Monitor pipeline_summary.json + pipeline_events.jsonl for bottlenecks
- Cleanup after big runs: python scripts/pipeline_cleanup.py --confirm --keep-last 2 --min-age-hours 24

## Presets and refinement
- Local refinement: scripts/run_refine_local.sh (Mistral 7B 4bit default)
- Monitor refine progress: scripts/monitor_refine_progress.py
- For full pipeline teaching, Ollama must be running; lite pipeline works offline

## Troubleshooting quick hits
- PDFs: ensure pdftotext is installed; missing => empty extracts
- GPU: verify with nvidia-smi and scripts/diagnostics.py
- Access Guard rekey after core module changes: CHAPPIE_ACCESS_REKEY=1

## Tests
- pytest
- python testsuite.py

## When adding features
- Update help content in interfaces/help_content.py if user-facing behavior changes.
- Update docs if new flags, modes, or pipeline steps are introduced.
