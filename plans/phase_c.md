# Phase C (Post-Beta) - Plan by Folder

## chappie_core/
- Plugin system: module registry, capability manifests, signature validation.
- Hybrid layer gating (deterministic + LLM) with policy hooks.
- Experiment manager + A/B/C evaluation orchestration.
- Dataset mix optimizer inputs + skill-gap map metadata.

## workflows/
- Delta-training pipeline steps + drift reports.
- Time-travel replay hooks (deterministic re-run with identical seeds).
- Synthetic data lab gating (policy tokens only).

## interfaces/
- Module builder UI (create/test/sign modules).
- Experiment dashboard (A/B results, regressions).
- Skill-gap map view (model strengths/weaknesses).

## memory/
- Memory budgets + decay policy.
- Contradiction graph + evidence scoring.

## reasoning/
- Step-aware retrieval + focus manager.
- Metacognition layer (confidence + evidence + unknowns).

## scripts/
- Deterministic test harness + replay runner.
- Synthetic data lab runner (gated) + audit reports.

## storage/
- Experiment artifacts (runs, diffs, metrics).
- Module signatures + capability packs.

## tests/
- Deterministic replay tests.
- Plugin signature verification tests.
