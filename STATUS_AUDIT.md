# Status Audit (2026-01-04)

Scope:
- final_plan.md status
- Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md status
- Menu/shortcut wiring + smoke check

## Summary
- Plan is not fully completed; Phase A is mostly implemented in code, but several items remain partial or unvalidated on real data/GPU.
- Phase B/C are largely unstarted (design-level only).
- No active PATH_TO_/REPLACE_/TODO_/CHANGEME placeholders in configs or tasks; only doc references remain.

## Phase A (final_plan.md)
- A1 Pipeline Reliability: done in code (locks, resume summary, GPU-first gate, auto-verify). Needs real-world runs to confirm.
- A2 Security Gates: mostly done (Access Guard coverage + AG-CA in hub). Requires audit of any new network edges.
- A3 Observability + Recovery: done (fatal policy, log router, step snapshots, recovery state).
- A4 Deterministic LLM Interface: partial. KB profile switching is implemented; KB refresh/automation is still manual.
- A5 Training Engine Adapter: partial. Adapter wiring + stubs exist; real backends still TODO.
- A6 Jetson GPU-Only Profile: mostly done (preflight + benchmark overrides). Needs Jetson validation.
- A7 UI/UX: done in code (start menu, sidebar, input router, task manager).

## Phase B/C (final_plan.md)
- B1-B4, C1-C3: not implemented (design targets only).

## User Notes (Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md)
- Quality summaries too shallow / teaching unit length: open (model tuning + chunk sizing).
- PDF parsing via Firefox (OCR/render correctness): open (no Firefox-based extraction path).
- Teaching units should include full-file citations per document: partial (per-file transcribe output supported, but per-doc unit grouping not enforced end-to-end).
- Internet search + web server + docs kept current: partial (providers and hub implemented; full doc audit still pending).
- Task manager with foreground control + detailed ETA: partial (task list + logs exist; no foreground attach/ETA).
- Sidebar CPU alignment: done.
- Transcribe performance: partial (auto per-file output + max-performance preset exist; auto switch to max-performance for large runs not enforced).
- Transcribed output split per PDF/dir: done (per-file output on large runs).
- Full sequential file processing w/ re-checks: open (requires pipeline-level strategy and loop controls).
- CLI output consistency (wizard vs args): done (assistant/harvest now run via run_chappie).

## Menu / Shortcuts (End-to-End)
- Static wiring check: all start menu actions are mapped; all help shortcuts are mapped.
- CLI smoke test (non-interactive): `menu`, `help`, `quit` run successfully; menu shows shortcuts.
- Heavy actions (pipeline/workflow/todo/etc) not executed in the smoke run.

## Deep Dive Plan (2.5h, 20-min blocks)
1) Docs parity sweep (20m): done (CHAPPIE_LOGIC step order updated; README/Benutzer already matched).
2) CLI parity (20m): done (assistant/harvest now run via run_chappie).
3) Pipeline resume/manifest sanity (20m): run one lite pipeline with resume and verify manifest/status.
4) Quality gate path (20m): run quality gate on sample data using dataset keywords.
5) Task manager UX (20m): add ETA placeholders + foreground attach plan (design + stub).
6) Transcribe perf policy (20m): enforce auto max-performance on large runs (if not already).
7) KB refresh task (20m): add a simple todo task to run scripts/chappie_llm_train.py.
8) Close loop (10m): update LEARN_NOTICES.md + final_plan.md status bullets.
