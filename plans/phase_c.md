# Phase C (Post-Beta) — Early Roadmap Notes

## C1 Plugin-System & Capability Store
- Goal: Make new features modular by letting teams build, test, sign, and publish Capabilities (plugins) that Chappie can discover and enforce via Access Guard.
- Tasks:
  1. Define a `scripts/module_builder.py` CLI that scaffolds a capability bundle + manifest (name, version, policy requirements, entry points).
  2. Build a signed package format (`storage/capabilities/<name>/<version>`) with metadata and integrity hashes; integrate with `chappie_core/integrity`.
  3. Create a `capability_store` registry + CLI (`scripts/capability_store.py`?) that lists available modules, enforces policy tokens, and interacts with Access Guard for revocation.
  4. Update interfaces (CLI, hub) to show capability catalog + install/enable toggles per mission.

## C2 Hybrid Layer & Adaptive Data Tuning
- Goal: Layer deterministic pipeline logic with LLM reasoning + adaptive tuning (priority weighting, delta training) for more intelligent curriculum flows.
- Tasks:
  1. Expand `workflows/` to expose `AdaptiveDataTuner` that tracks coverage/diversity metrics and suggests sampling/quality thresholds.
  2. Integrate the `MemoryManager` (STM/MTM/LTM) + RKC so that reasoning steps can inform data selections (e.g., focus on undertrained knowledge gaps).
  3. Sketch the `Time-Travel Debugger` + `Capability Firewall` instrumentation for Phase C compliance planning (logs, seeds, replay).
  4. Document the hybrid architecture in `CHAPPIE_LOGIC.md` + `CHAPPIE_PROJEKT_DOKUMENTATION.md` with sequence diagrams.

## C3 Deploy Assistant & Edge Swarm
- Goal: Provide multi-device orchestration, Jetson-first presets, and deterministic multi-node coordination (Elastic Pipeline + Edge Swarm).
- Tasks:
  1. Update `scripts/run_chappie_tmux.py`/hub client to expose Jetson/Edge health + GPU stats in the sidebar (building on Phase B sidebar work).
  2. Prototype the `Swarm Orchestrator` scheduler (perhaps `workflows/swarm_scheduler.py`) to queue steps across GPUs/nodes with capability tokens, failover, and auditing.
  3. Track resource budgeting for Jetson deployments (CPU/GPU/RT). Link Jetson voice I/O (planned Phase A) with the orchestrator for remote control.
  4. Document the entire deploy stack in `CHAPPIE_PROJEKT_DOKUMENTATION.md` and align README/manifest to highlight the Jetson-first story.

## Tracking / Testing
- Extend `plans/phase_b.md` style notes with Phase C tasks as we complete them so no detail gets lost.
- Use the new dataset index & lineage hooks as foundations for the compliance/Trust stories in Phase C.
