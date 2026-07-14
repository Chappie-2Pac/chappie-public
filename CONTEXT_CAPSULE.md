# CONTEXT_CAPSULE.md

Purpose:
- Condensed project context for onboarding a new human or LLM quickly.
- Snapshot of architecture, key modules, and current priorities.

Status (snapshot):
- Chappie is in alpha; core features work, GPU pipeline runs are ongoing.
- Local refinement runner is in use (transformers + Mistral 7B, 4bit).
- Monitoring helpers exist for long refinement runs (see scripts/monitor_refine_progress.py).

Project vision:
- Chappie is a modular exo-skeleton for LLM work: harvest, curate, teach, and deploy.
- Primary target: senior-friendly assistant running on Jetson Orin Nano 8GB Super.

Core architecture (high level):
- Core: chappie_core/core.py + execution_pipeline.py + constraints.py + lifecycle.py
- Memory: STM/MTM/LTM in memory/ + MemoryManager routes writes and RKC decisions
- Reasoning: reasoning/ (Planner, Decomposer, Verifier) + RKC (reflexive curation)
- Interfaces: CLI, LLM adapters, STT/TTS, UI layers (status bar, pipeline progress, sidebar)
- Pipelines: workflows/data_curation_pipeline.py (lite/full) + pipeline builder
- Workflows: YAML runner for repeatable tasks (workflows/examples)

Security + integrity stack:
- Access Guard (chappie_core/access_guard.py): passphrase gate for internet features.
  - derived mode: passphrase = manifest fingerprint + device_id + CA epoch
  - mismatch => session + localhost-only policy
  - rekey => CHAPPIE_ACCESS_REKEY=1 after authorized changes
- AG-CA (chappie_core/access_guard_ca.py): certs, scopes, trust score, revocation
- Network policy (chappie_core/network_policy.py): URL/host/port allow/deny
- Module integrity (chappie_core/module_integrity.py): hash ledger + verify/restore
- Log router (chappie_core/log_router.py): human_summary.log + security_events.jsonl

LLM function development (current):
- Deterministic template-only pipeline: chappie_core/llm_interface.py
- CLI mode: python scripts/run_chappie.py --mode llm-interface --llm-prompt "Status?"
- Next steps: expand intent routing, RKC dictionary, teaching-units for Chappie itself,
  and optional hybrid LLM augmentation (guarded by Access Guard scopes).
 - Local refinement runner: scripts/run_refine_local.sh (offline, transformers backend).

Pipeline + builder:
- Pipeline builder: scripts/pipeline_builder.py (templates + preflight)
- Auto verifier: scripts/auto_pipebuilder_verifier.py
- Todo runner: scripts/chappie_todo.py (parallel scheduling, GPU-aware)

CLI shortcuts (selected):
- start (main menu), pipeline-builder, pipe-verify, harvest, workflow-list, to-do
- tasks / task log <id> for background task logs
- continue / run_chappie_continue.py for resume after crash

Key paths:
- storage/pipelines/<run_id>/ (pipeline workspaces)
- storage/artifacts/ (workflow artifacts)
- storage/errors/fatal_errors.jsonl
- storage/logs/human_summary.log
- storage/logs/security_events.jsonl
- storage/access_guard/* (certs, trust scores)
- storage/integrity/module_hashes.json (module ledger)
- storage/todo/pipeline_todo.json (todo plan)

Open tasks (non-GPU):
- qBittorrent CLI search provider integration (no WebUI)
- custom search engine (future)
- RKC dictionary + Chappie-LLM design
- additional doc updates for new modules

Open tasks (GPU):
- CUDA/NVML re-check after pipeline completes
- GPU-only verification for pipeline steps (scan/transcribe/teach)
- minimal GPU transcribe test
 - validate long local refinement throughput and quality on larger batches

Design principles:
- GPU-first, no silent CPU fallback
- minimize overhead, modularize for clarity and speed
- strong safety gates for internet access and pipeline steps
