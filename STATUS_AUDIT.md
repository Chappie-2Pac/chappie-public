# Status Audit (2026-01-04)

## Recheck (2026-11-28)

- `custom-llm-lab/data_curator/` wird als integrierter Chappie-Baustein behandelt:
  Full-Mode-Kuratierung, Provenienz, Teaching Units, Qualitätsprüfung und
  Vorbereitung für den Unsloth/QLoRA-Trainingspfad bleiben im selben Projekt.
- Der lokale Qualitätsumbau wurde mit `129 passed` in `tests/` geprüft.
- Syntaxprüfung und `git diff --check` sind für die geänderten Projektdateien
  sauber; die kritischen Flake8-Regeln (`E9,F63,F7,F82`) sind für alle
  geänderten und neuen Python-Dateien sauber.
- Die optionale Projektgruppe `.[training]` dokumentiert die GPU-/Unsloth-
  Abhängigkeiten, ohne die leichte Basisinstallation zu vergrößern.
- Lokale Reports, Trainingsdaten, Runs, Caches und `work/` bleiben ignoriert
  und werden nicht in den Quellcommit aufgenommen.

## Recheck (2026-11-01)

- Der live verwendete Transformers-Modellpfad in `storage/config.json` zeigte
  noch auf `/home/christoph/...`; er verweist jetzt repo-relativ auf das lokal
  vorhandene Mistral-7B-Modell. Config-Ladeprobe: `model_exists=True`.
- `tesseract-ocr-deu` wurde als isolierte Systemabhängigkeit installiert; es
  gab keine Paket-Upgrades oder Entfernungen.
- `tesseract --list-langs` meldet jetzt `deu`, `eng`, `osd`; der konfigurierte
  OCR-Default `deu+eng` ist damit vollständig.
- `python3 scripts/diagnostics.py`: `STATUS: HEALTHY`; GPU ist die NVIDIA GTX
  1660 Ti mit 6.0 GB.
- `scripts/diagnostics.py`: `STATUS: HEALTHY`; die abschließende Suite meldet
  `131 passed, 1 skipped`. Eine zwischenzeitliche isolierte Quality-Gate-
  Interaktion war nicht reproduzierbar; `git diff --check` ist ebenfalls grün.
- Offen bleiben nur optionale `llama_cpp`/`llama-cli`; `orjson`,
  `faster-whisper`, Torch und Transformers sind in der Projektumgebung vorhanden.
- Die projektinterne `.venv` war auf den historischen Pfad `/home/christoph/...`
  verankert und hatte fehlende Interpreter-Links. Die drei fehlenden Links
  wurden minimal auf `/usr/bin/python3.10` gesetzt; es wurden keine Pakete
  überschrieben oder neu installiert. Venv-Diagnose und Suite sind danach grün.

Scope:
- final_plan.md status
- Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md status
- Menu/shortcut wiring + smoke check

## Summary
- Plan is not fully completed; Phase A is mostly implemented in code, but several items remain partial or unvalidated on real data/GPU.
- Phase B1-B3 implemented (builders + connectors + hub client/pairing); B4/C pending.
- No active PATH_TO_/REPLACE_/TODO_/CHANGEME placeholders in configs or tasks; only doc references remain.
- Network re-audit completed (Access Guard + policy checks verified for network scripts).

## Update (2026-01-11)
- Network re-audit confirmed: Access Guard + policy checks cover search/download/LLM scripts.

## Phase A (final_plan.md)
- A1 Pipeline Reliability: done in code (locks, resume summary, GPU-first gate, auto-verify). Needs real-world runs to confirm.
- A2 Security Gates: mostly done (Access Guard coverage + AG-CA in hub). Requires audit of any new network edges.
- A3 Observability + Recovery: done (fatal policy, log router, step snapshots, recovery state).
- A4 Deterministic LLM Interface: done (KB profile switching + CLI overrides + todo runner KB refresh/verify tasks).
- A5 Training Engine Adapter: done (training adapter status/export + transformers backend + GPU-first gate).
- A6 Jetson GPU-Only Profile: done (Jetson GPU-only preflight includes training + per-step benchmark overrides).
- A7 UI/UX: done in code (start menu, sidebar, input router, task manager).

## Phase B/C (final_plan.md)
- B1-B3: implemented (builders, connectors, multi-device hub tooling).
- B4, C1-C3: not implemented (design targets only).

## User Notes (Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md)
- Quality summaries too shallow / teaching unit length: open (model tuning + chunk sizing).
- PDF parsing via Firefox (OCR/render correctness): open (no Firefox-based extraction path).
- Teaching units should include full-file citations per document: partial (per-file transcribe output supported, but per-doc unit grouping not enforced end-to-end).
- Internet search + web server + docs kept current: partial (providers + hub client/pairing implemented; full doc audit still pending).
- Task manager with foreground control + detailed ETA: partial (ETA estimates + attach log with /send; no true stdin TTY attach).
- Sidebar CPU alignment: done.
- Transcribe performance: partial (auto per-file output + max-performance for large runs enforced; still needs GPU utilization tuning).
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
3) Pipeline resume/manifest sanity (20m): done (lite run + resume verified).
4) Quality gate path (20m): done (dataset keyword run verified).
5) Task manager UX (20m): done (ETA placeholder + attach stub + task info).
6) Transcribe perf policy (20m): done (auto preset flips to max-performance on large runs).
7) KB refresh task (20m): done (A4 todo tasks already run chappie_llm_train.py).
8) Close loop (10m): done (LEARN_NOTICES + final_plan updated).
