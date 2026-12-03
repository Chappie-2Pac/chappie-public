# Final Plan: Project Chappie

## Goals (from README)
- Strukturieren komplexer Aufgaben.
- Systeme vergleichen und iterativ verbessern (A/B -> C).
- Reflexives Wissen speichern, transparent und nachvollziehbar.
- Benutzerfreundlich fuer Mensch und LLM, ohne Autonomie.
- Chappie als Chat/LLM-Booster ("Exo-Skelett") fuer schwache und starke LLMs.
- 1:1 Texttreue aus PDF/Video/Web (kein Stille-Post-Effekt).
- Audit-ready Reports pro Run (Quality/Coverage/Eval).
- Training nachvollziehbar, vergleichbar, versioniert.
- Offline/Edge ist first-class, nicht second-class.

## Constraints
- Keine Autonomie, keine externen Aktionen ohne User.
- Ordnerstruktur stabil halten; Aenderungen dokumentieren.
- ASCII-First fuer Texte.
- Tests muessen nach relevanten Aenderungen laufen.
- Frontend-LLM bleibt deaktiviert, bis explizit anders entschieden.
- Keine militaerische Nutzung: Durch Design/Policy strikt verhindern (Offizielle Builds + Services erzwingen).
- Lizenzmodell muss Non-Military erzwingen; OSI-Open-Source ist damit nicht kompatibel.
- Keine stillen Modell-Downloads: Training nur mit lokalen Modellen oder explizitem Download-Flag.

## Known blockers (current)
- The supported 1.0 workflow assumes an operator-curated source folder. The
  deterministic gates, provenance checks, and fail-closed training path are
  the required release scope; `auto allow` records the operator's prior
  selection and `--pipeline-operator-curated` explicitly makes that selection
  the approval basis for full export. Neither flag is an arbitrary-raw-data
  relevance classifier or semantic proof.
- The independent two-reviewer gold-standard evidence for 220 Packet-Items
  (200 real non-control units plus 20 controls) is the required semantic gate
  for the complete 1.0 release. It is still incomplete and must
  not be claimed as proof of universal semantic perfection. The operator-
  curated workflow may remain available as a scoped mode with this gate
  explicitly external.
- GPU tests can fail if another pipeline is already using the GPU; this is a
  runtime-resource boundary, not a reason to silently fall back to CPU.
- Jetson installation is supported from a checked-out repository or a
  user-approved historical source; no public Chappie 1.0 GitHub release exists
  yet. SSH is not required (local screen install planned). USB deploy remains
  deferred.

## Potential gaps / watchouts (audit list)
- ~~PDF extraction in `custom-llm-lab/data_curator/extract_content.py` needs `pdfminer.six` in
  requirements or preflight checks.~~ (done: added to requirements.txt)
- ~~Per-file transcribe outputs must create parent dirs before writing.~~ (done: `scripts/transcribe_media.py`)
- ~~Pipeline script runner must fall back when `sys.executable` is stale.~~
  (done: `workflows/data_curation_pipeline.py`)
- ~~Access Guard coverage for new network scripts should be re-audited~~
  (done: verified Access Guard entrypoints + network policy checks for search/download/LLM scripts).
- ~~custom-llm-lab defaults/paths (e.g., `scan.py` uses `~/Downloads`) should stay parameterized.~~
  (done: `scan.py` now uses `--root`/`CHAPPIE_SCAN_ROOT`).

## Roadmap (Prioritaeten)

### Must (Alpha-Exit, GPU-first + stabil)
- Training-Engine Adapter: Unsloth/Transformers/NeMo als austauschbare Backends.
- Pipeline-Orchestrierung: Queue + Resume + Step-Idempotenz + Auto-Verify.
- Security-Ende-zu-Ende: Access Guard + AG-CA Scopes + Network-Policy fuer alle Netzkanten.
- Beobachtbarkeit: Human-Log + Event-Log + Fatal-Error-Policy + Recovery.
- Deterministisches LLM-Interface mit KB-Layern (Docs + Code) + KB-Auswahl pro Kontext.
- Jetson-Profile + Preflight: GPU-only erzwingen, CPU-Fallback nur explizit.

### Wish (Beta)
- Visualer Pipeline/Workflow-Builder (TUI) + Presets + Auto-Preflight.
- Connector-Library: Webhooks, Filesystem-Watch, Email, Torrent, Web-Search, Chatlog.
- Multi-Device Hub (Laptop/Jetson/Server) mit Zertifikaten + Handshake.
- Auto-Tuning: Benchmark pro Step + Hardware-Profile.
- Dataset-Lineage + Versionierung (Input -> Units -> Train -> Deploy).

### Optional (Post-Beta)
- Plugin-System fuer neue Module/Builder (n8n-aehnliches Ecosystem).
- Hybrid-Layer: deterministisch + LLM (gated, GPU-aware).
- Deploy-Assistent fuer modulare Builds + schlanke Forks.
- Phase F: Trust/Governance Layer fuer Non-Military Enforcement (siehe Phase F unten).

## Zielbild (Wettbewerb)
- Gegen n8n: GPU-first, Offline/Edge, deterministische Layer, Datenpipeline + Training in einem Tool.
- Gegen Unsloth/NeMo: Orchestrator obendrueber (End-to-End statt nur Training).

## Proof Commitments (Manifest + Blueprint)
- Deterministische Pipeline-Checks mit klaren Run-Manifests.
- Golden Datasets + Reference Models fuer messbare Verbesserungen.
- A/B Evaluation + Regression-Alarm als Standard.
- Model Cards aus Provenance + Quality + Eval.

## Execution Backlog (sequenced, vorrausschauend)

### Phase A (Alpha-Exit)
- A1 Pipeline Reliability
- ~~A1.1 Step-Idempotenz + Locking konsolidieren~~
  (done: Teach-LLM resume skip + teach output checks + extract/build/chunk/dedup/teach markers +
  lock acquire/release/fail events + lock stats in pipeline_status + manifest checkpoints for lock events +
  extract per-file overwrite on rerun + extract merge tracking for transcribe resume).
  - ~~A1.2 Resume-Status in Pipeline-Summary + session_state.~~ (done: `pipeline_summary.json` + `session_state.json`)
  - ~~A1.3 Auto-Verify + GPU-first Gate~~
    (done: auto_verify defaults wired + batch_curation allow-cpu passthrough + resume persists --allow-cpu).
- A2 Security Gates
  - ~~A2.1 Access Guard Coverage fuer alle Netzwerkpfade~~
    (done: ensure_access_guard in run_chappie/chappie_fetch/assistant_cli + hub access guard check).
  - ~~A2.2 AG-CA Enforcement fuer Hub + Multi-Device Handshake~~
    (done: AccessGuardCA issue/verify/revoke + hub cert enforcement).
  - ~~A2.3 Network-Policy Default-Profile + Allowlist-UI.~~
    (done: network policy profiles + CLI UI in interfaces/cli.py).
  - ~~A2.4 Access Guard + Network-Policy fuer alle unterstuetzten externen Scripts mit Netzwerkzugriff~~
    (done: mistral_download, model_manager download_from_url and supported refinement providers).
    Historical Ollama scripts remain private archive material and are not a supported product path.
  - ~~A2.5 Localhost-Policy fuer unterstuetzte HTTP-Backends: explizite User-Intent Gate + Logging.~~
    (done: network policy checks + Access Guard in supported refinement paths; Ollama is not supported)
  - ~~A2.6 Auto-Install (apt/pip in batch_curation) nur mit explizitem Flag + Security-Log.~~
    (done: auto-install opt-in + security log in batch_curation)
- A3 Observability + Recovery
  - ~~A3.1 Fatal-Error-Policy~~ (done: retry/backoff policy + GPU-overload handling for resume).
  - ~~A3.2 Human-Log + Event-Log konsistent~~
    (done: workflow + hub human logs; workflow events always written).
  - ~~A3.3 Step-Durations + Status-Snapshots (Debug-Overlap in Pipelines).~~ (done: step snapshots + durations in summary)
- A4 Deterministisches LLM-Interface
  - ~~A4.1 KB-Profil Auswahl (docs vs code) per setting/context.~~
    (done: CLI context overrides + settings example aligned)
  - ~~A4.2 KB-Refresh Task + Verifikation (todo runner).~~
    (done: todo default tasks + todo ticket verification)
- A5 Training-Engine Adapter
  - ~~A5.1 Adapter-Interface (run/train/status/export).~~
    (done: training report/export manifest + status helpers wired into train step)
  - ~~A5.2 Transformers/Unsloth Backend anhaengen (GPU-first).~~
    (done: transformers backend implements basic training + GPU-first gate)
  - ~~A5.3 NeMo/Megatron Stub (cluster-spaeter).~~
    (done: nemo stub + engine registry entry)
- A6 Jetson GPU-Only Profile
  - ~~A6.1 GPU-Preflight hart erzwingen, CPU-Fallback nur explizit.~~
    (done: Jetson preflight now includes training engines + GPU gate)
  - ~~A6.2 Benchmark + Auto-Tuning pro Pipeline-Step.~~
    (done: per-step benchmark overrides wired via BenchmarkRunner)
  - A6.3 Jetson Voice I/O: STT + TTS, Audio-Device Setup (USB Soundkarte), Smoke Tests.
- A7 UI/UX
  - ~~A7.1 Startmenue als Hauptmenue (shortcuts aus Help integrieren).~~
    (done: `menu/menue` zeigt Start-Prompt + Quick Actions wie beim Start)
  - ~~A7.2 Sidebar/Statusbar (Hardware + Status + Shortcuts).~~
    (done: Sidebar mit System/Tasks/Prozessen + Sidecar-Viewer + GUI + tmux Mode)
  - ~~A7.3 Input-Router: CLI bleibt steuerbar waehrend Jobs laufen.~~
    (done: Background-Tasks + attach/send + SIGINT routing)

### Phase B (Beta)
- ~~B1 Visualer Pipeline/Workflow-Builder (TUI) + Presets + Auto-Preflight.~~
  (done: TUI for pipeline_builder + workflow_builder with presets + auto-preflight)
- ~~B2 Connector-Library (Webhooks, Filewatch, Email, Torrent, Web-Search, Chatlog).~~
  (done: connectors runner + filewatch/chatlog/webhook/web_search/torrent/email)
- ~~B3 Multi-Device Hub (Laptop/Jetson/Server) mit Zertifikaten + Trust.~~
  (done: hub client + device pairing + trust updates + hub client defaults)
- B4 Dataset-Lineage + Versionierung (Input -> Units -> Train -> Deploy).
  - B4.1 Dataset Explorer: Coverage/Quality Reports + Quellen-Tracking. (partial: CLI summary + TUI view + dataset_explorer test + lineage_id exposure)
  - B4.2 Lineage metadata pipeline: `dataset_version.json` now stores a deterministic `lineage_id` via `chappie_core.lineage.compute_lineage_id`, the training registry/audit bundle reference the path, Dataset Explorer shows diffs (added/removed/unchanged/limited), and `storage/dataset_versions.jsonl` plus `scripts/dataset_index.py` provide a quick, CLI-friendly index. Tests validate the hash + explorer diff behavior (`tests/test_lineage.py`, `tests/test_dataset_explorer.py`), so this step is effectively complete; polish ideas include CLI integration tests and wider audit bundle links.
  - B4.2 Lineage Diff Viewer: Run A vs B (was hat sich geaendert, warum besser/schlechter). (partial: scripts/lineage_diff.py + overview diff)
  - B4.3 Provenance Chain: Hashes von Quelle -> Unit -> Train (Basis, nicht crypto; audit-ready).
    (partial: dataset_version.json + training report hash/args)
  - B4.4 Audit Bundle: Quality/Coverage/Eval pro Run als Report-Paket.
    (partial: training_report.json + training_eval script + audit_bundle)
  - B4.5 CLI/Batch-Curation normalisieren wiederholte `--pipeline-train-arg`/`--train-arg`-Tokens zu `--train-arg=...`, damit Training Flags mit `--` zuverlässig durchkommen (done).
  - B4.6 Dataset Explorer zeigt jetzt Dataset-Diff-Statistiken (added/removed/unchanged/limited + previous_run_id), was die Lineage-Bridge zur vorherigen Version schließt (done).
  - B4.7 Lineage-ID-Generator ausgelagert nach `chappie_core.lineage.compute_lineage_id` und mit `tests/test_lineage.py` abgesichert; die von `workflows/data_curation_pipeline._write_dataset_version` verwendete Hash-Funktion ist damit wiederholbar und prüfbar (done).
  - B4.8 Dataset Versions Index (`storage/dataset_versions.jsonl`) und `scripts/dataset_index.py` ermöglichen schnelle Audits der Lineage-Historie, ohne jeden Workspace zu öffnen (done).
  - B4.6 Dataset Explorer zeigt jetzt Dataset-Diff-Statistiken (added/removed/unchanged/limited + previous_run_id), was die Lineage-Bridge zur vorherigen Version schließt (done).
- B5 Run Templates: One-click Presets fuer klare Use-Cases (Support/Training/Audit).
  (partial: pipeline presets + train-curriculum/train-unsloth + template packager/validator + preset preview)

### Phase C (Post-Beta)
- C1 Plugin-System fuer neue Module/Builder (n8n-aehnlich).
  - Module Builder (UI + CLI) zum Bauen/Testen/Signieren/Deployen von Modulen.
  - Capability Store fuer signierte Module + Policy-Packs.
  - Capability Packs: vordefinierte Safety-Bundles (Legal/Medical/Education).
- Plan file: `plans/phase_c.md` sketches the Plugin/Capability, Hybrid, and Deploy Assistant tasks so Phase C work has the same folder-level tracking as Phase B.
- C2 Hybrid-Layer (deterministisch + LLM, gated + GPU-aware).
  - Adaptive Data-Tuning: Qualitaet/Coverage/Diversity statt nur Speed.
  - Delta-Training Engine: nur auf Daten-Deltas trainieren + Drift-Reports.
  - Living Curriculum: Curriculum passt sich an Zielniveau/Lernerfolg an.
  - Model Skill Graph: Sicht auf Staerken/Luecken pro Modell (Skill-Gap Map).
- C3 Deploy-Assistent fuer modulare Builds/Forks.
  - Swarm Orchestrator: Tasks ueber mehrere GPUs/Jetsons verteilen.
  - Edge Swarm Mode: deterministische Verteilung ohne Datenleaks.
  - Elastic Pipeline: Auto-Scale je Step + Queue-Manager + Cold-Start Cache.
  - Jetson-first Presets: Edge-Runs mit klarem Qualitaetsbudget.
- C4 Observability+: Shadow Runs + Time-Travel Debugger (Run reproduzierbar zurueckspulen).
  - Deterministic Test Harness: Gold-Tests pro Pipeline-Step.
  - Fidelity Test Suite: Golden PDFs/Videos/Web als 1:1 Texttreue-Checks.
  - Pipeline Dry-Run: Kosten/Time-Estimate vor Ausfuehrung.
- C5 Data Quality + Rights
  - Active curation loop: Eval-Failures -> neue Daten/Filter.
  - Rights-aware ingestion: Lizenz-Classifier + Provenance-Score Gate + PII/Risk Scan.
  - Teaching-Unit Style Lint: Struktur/Citations/Quality Thresholds.
  - Dataset Mix Optimizer: Coverage/Overlap/Diversity fuer Sampling.
  - Curriculum Diffs: was neu ist, was besser wird.
  - Synthetic Data Lab (gated; Phase F tokens): kontrollierte Synthetic-Unit Erzeugung.
- C6 Memory + Reasoning
  - Episodic vs Semantic Memory, Verdichtung mit Provenance.
  - Memory Budgets + Decay, Contradiction Tracker statt Ueberschreiben.
  - Evidence Scoring + Metacognition (confidence + evidence + unknowns).
  - Step-aware Retrieval + Focus Manager + Memory Routing.
  - Curated Memory Views + Intuition Checks (rule-based Warnungen).
  - Symbiosen: Pipeline -> Memory, Memory -> Pipeline, Eval -> Auto-Tuning, Access Guard -> Reasoning.
- C7 Experiment + Eval
  - Experiment Manager: A/B/C Runs + Regression-Alarm.
  - A/B Evaluation Engine + Report Templates als Standard.
  - Model Card Builder: automatisch aus Provenance/Eval/Quality.

### Phase D (Hub Console + Ops + Marketplace)
- D1 Hub Web Console: Live Dashboard (GPU/CPU/Health/Queue), Run Control (Start/Stop/Resume + Flags).
- D2 Policy Center + Audit Log: Access Guard Entscheidungen, Cap-Tokens, Revocations, Pipeline-Events.
- D3 Dataset/Model Explorer UI: Lineage/Provenance, Coverage/Quality, Model Cards, Eval-Vergleich.
- D4 Hub API: Templates, Run Scheduler, Dataset/Model Registry Endpoints, Compliance Export (PDF/JSON).
- D4.1 One-click Trust Report: Provenance + Quality + Eval als PDF/JSON.
- D5 Plugin Marketplace: signed modules + policy packs + capability manifests.
- D6 Security-First Hub: explizit aktivierbar, default localhost/VPN, Role-Based Access.

### Phase E (Ecosystem + Enterprise + Network Effects)
- E1 Verified Datasets: Provenance-Badge + Rights-Status + Quality-Score.
- E2 Shared Templates: reproduzierbare Pipeline-Rezepte fuer gelaeufige Use-Cases.
- E3 Data/Model Bounties + Leaderboard: messbare Verbesserungen + Benchmarks.
- E4 Enterprise Packs: Compliance Checklists + Policy-Controlled Sharing.
- E5 Editions: Chappie Lite/Pro/Edge + Trusted Data Streams (token-gated).
- E6 Golden Datasets + Reference Models: 1-2 oeffentliche Showcases.
- E7 Revenue Paths: B2B Service, Managed Deployments, Specialized Workflows, Training/Consulting,
  Premium-Trainingssets im Abo.

### Phase F (Governance + Trust, Non-Military Enforcement)
- F0 Decisions: Lizenzmodell, Trust-Service Scope, Daten-Delivery (Streaming vs Dump).
- F1 Policy-Matrix: verbotene Nutzungen + Capabilities + klare Deny-Gruende.
- F2 Lizenz + Terms: Non-Military, non-OSI; offizielle Builds nur mit Zustimmung.
- F3 Signed Builds + Attestation: Signaturen pruefen, Tamper blocken.
- F4 Capability-Tokens: High-Risk Features nur mit Server-Token (kurzlebig, revocable).
- F5 Premium-Daten/Weights: keine Rohdaten-Ausgabe; nur serverseitiges Training/Streaming mit
  per-Run Keys + Watermarking + Export-Block.
- F6 Anti-Exfil: Rate-Limits, Export-Guards, no-raw-dataset, per-run audit logs.

### Tests
- Lineage export/diff tests (golden sample runs).
- Report schema tests: dataset explorer summary validated via `tests/test_dataset_explorer.py`.
- F7 Global Trust Service: Registry, Revocation, Audit, Abuse-Response.
- F8 Compliance/Red-Team: Bypass-Tests (offline, tampered, replay, token theft).
- F9 Policy-Proof Output: Nachweisbare Policy-Konformitaet pro Output.
- F10 Provenance Ledger (crypto): kryptografische Herkunftskette pro Teaching-Unit.
- F11 Signed Outputs + Tamper-Evident Logs: Reports/Model Cards signieren.
- F12 Offline Mode mit Signed Provenance (verifizierbar, aber ohne Trust-Server nur eingeschraenkt).

## Plan nach Ordnerstruktur
Hinweis: Detaillierte Ordner-Plaene je Phase liegen in:
- plans/phase_b.md
- plans/phase_c.md
- plans/phase_d.md
- plans/phase_e.md
- plans/phase_f.md

### chappie_core/
- Run-Defaults: `workflow_defaults` + `pipeline_defaults` weiter ausbauen.
- Reasoning-Profile je Modul (fast/adaptive/deep) konsolidieren.
- Settings-Migrationen robust halten (Merge + Defaults).
- Connectors: Registry + Base + Network-Policy Hooks (done).

### interfaces/
- Einheitliche Prompt-Layouts fuer LLM-Front, Mistral, Booster.
- Settings-UI pro Modul/Workflow (nur relevante Optionen anzeigen).
- Onboarding-Flow fuer neue Nutzer (kurze Guided CLI).
- Interface-Layer-Manager (Statusbar, Pipeline-Progress, Sidebar). (done: interface_manager + layers)
- Sidebar rechts: Hardware-Status + Prozessliste + Chappie-Status (langsam aktualisiert). (done: sidebar stats + processes + tasks)
- Eingabe-Router: waehrend Scripts laufen bleibt CLI steuerbar (stdin wird abgefangen). (done: task manager attach/send + SIGINT)
- Sidebar rechts: Hardware-Status + Prozessliste + Chappie-Status (langsam aktualisiert).
- Eingabe-Router: waehrend Scripts laufen bleibt CLI steuerbar (stdin wird abgefangen).

### UI Runtime (Sidebar/Taskmanager)
- Layout-Engine fuer 2 Spalten (links CLI, rechts Sidebar), Fallback bei zu schmalem Terminal. (done: inline columns + merge fallback + sidecar)
- Sidebar-Quellen: GPU/CPU/RAM (nvidia-smi/torch/proc), Prozessliste (ps/proc), Status-Events. (done)
- Status-Aggregator: gefilterte Meldungen aus Pipeline/Errors/Workflow. (done: status_messages + pipeline events)
- Update-Throttling (z.B. 1-2s) fuer geringe Performance-Last. (done)
- Input-Router: Child-Process ohne stdin; Ctrl+C sendet SIGINT an Child. (done)
- Xbox-Style: gruene Header, dunkler Look, Lava-Lampen-Animation im Idle-Modus. (done)

### workflows/
- Modul-Registry: deklarative Metadaten fuer Optionen/Abhaengigkeiten.
- Pre-Run-Checks fuer Modul-Symbiosen (z.B. Transcribe + OCR + Quality).
- Workflow-Templates fuer Chatlog/Downloads/Jetson-Sync.

### custom-llm-lab/
- Defaults/Paths parametrisieren (keine hard-coded ~/Downloads in core flows).
  (done: `scan.py` root/output parameterized via args/env).
- LLM-HTTP Zugriffe nur explizit + Access Guard/Policy Logs.
- Outputs/Schema stabil halten (teaching_units, training_ready_units).
- Premium-Data-Export blocken (Phase F): Rohdaten nur via Trust-Service, keine lokalen Dumps.

### scripts/
- Test-Suite erweitern (Auswahl + Quick + Full + Pipeline).
- Chatlog-Import: Standardpfad + Checks + Pipeline-Run.
- Downloads-Batch: sicherer Dry-Run + Report + Freigabe-Check.
- Jetson-Tools: Sync-Skripte (rsync) + Validierung.
- Bootstrap: system deps + venv + pip install (done: install_system_deps.py + bootstrap_chappie.py).
- Connectors Runner: `scripts/connectors.py` (done).

### memory/ + reasoning/
- Session-Summaries fuer Mensch/LLM konsistent formatieren.
- Memory-Qualitaetssignale fuer Curriculum-Ordering nutzbar machen.
- Memory Budgets + Decay + Contradiction Tracker.
- Evidence Scoring + Step-aware Retrieval + Focus Manager.

### storage/ + artifacts/
- Klare Ablage fuer Teaching-Units (lokal + Jetson).
- Registry-Updates fuer Runs/Modelle stabil halten.

## Execution Status (aktueller Stand)

Erledigt:
- Run-Defaults + Pre-Run-Settings fuer Workflow/Pipeline.
- Settings-Menu fuer Verhalten/Faehigkeiten/Features + Runs/Workflows.
- Test-Suite `scripts/test_suite.py`.
- Docs aktualisiert (README/Benutzer/Entwickler/Projekt-Doku).
- Beispiel-Pipeline mit `Beispiel.pdf` / `Beispiel_large.pdf`.
- Transcribe: Text/HTML/JSON-Unterstuetzung + Resume-Flag im Pipeline-Transcribe.
- Batch-Curation: Skip bereits gestagter Dateien (per Manifest).
- Chatlog-Pipeline (PDF-Review) inkl. Teaching-Units abgeschlossen.
- Historische Downloads-Batch-Snapshots `20251228_145225_batch01` und
  `20251228_185719_batch01` liefen komplett durch Pipeline
  (Teach/Quality/Eval/Train); diese IDs sind archivierte QA-Nachweise und kein
  erforderlicher aktueller Input.
- Interface-Layer-Stack + Sidebar + Background Task Manager (CLI bleibt aktiv).
- Xbox-Style UI Akzente (gruen, idle lava animation).
- Frontend-LLM deaktiviert (Policy-Gate + Settings).
- Assistant/Harvest Wizard laeuft ueber run_chappie (konsistente CLI-Ausgabe).
- Task-Manager: task info/attach (log follow + input send), ETA-Schaetzung, Task-Log-IDs stabilisiert.
- Pipeline: skip_step greift auch in langen Loops; auto max-performance bei grossen Transcribe-Runs.
- KB refresh Script fuer Docs/Code (scripts/kb_refresh.py) + Outputs in storage/llm.
- LLM interface KB overrides (CLI context) + todo runner KB refresh/verify tasks.
- Training adapter interface (status/export) + transformers backend (GPU-first).
- Jetson GPU-only preflight (train/transcribe/teach) + benchmark step overrides.
- Resume/Interrupt: Pipeline schreibt bei Abbruch manifest/status (state=stopped) + Resume-Status "interrupted".
- Quality Gate: Defaults nutzen Datensatz-Keywords (quality_keywords_from_dataset=true).
- Pipeline Cleanup: scripts/pipeline_cleanup.py (dry-run by default, loescht nur completed Runs).
- Pipeline Builder: Template "mistral-copilot-training" (Docs/Kurse + Stub-Training).
- Performance: faster-whisper Tuning-Flags + Rust-Engine Hooks (Chunk/Dedup) + optional Parquet-Mirror.
- UI: sidecar viewer (terminal + GUI) + tmux helper; menu shows startup prompt on demand.
- Bootstrap: system deps installer + one-shot env setup (bootstrap_chappie.py).
- Fast-Transcribe: default deny keywords entfernt (Filter jetzt opt-in).
- Session handoff aktualisiert in LEARN_BOOK (Restart-Prompt + Blocker).
- Teaching-Units pro Quelle: `*_by_source/` + Completeness-Report je Run.
- Code/Script-Analyse: weitere Sprachen + kontextbewahrendes Line-Chunking.
- Pipeline-Qualitaetsreport (Coverage + fehlende/geskipte Quellen).
- Custom-LLM-Lab Scan-Root parameterisiert (`scan.py --root`/`CHAPPIE_SCAN_ROOT`).
- Network Re-Audit: Access Guard + Policy fuer Netzpfade bestaetigt.
- Transcribe-Qualitaet: garbled retry + resume support vorhanden (Tests im Gesamt-Run).
- Phase B1: TUI Pipeline/Workflow Builder + Presets + Auto-Preflight.
- Phase B2: Connector-Library (filewatch/chatlog/webhook/web_search/torrent/email).
- Connectors: Runner + Registry + Config (storage/connectors.json).
- Phase B3: Hub client + device pairing + trust updates (multi-device).

Offen (naechste Schritte):
1) ~~Fast-Transcribe Pre-Extract stabilisieren: ffprobe Audio-Check + ffmpeg Fallback ohne HWAccel,
   Fehlergruende in preextract-Stats und Auto-Deny bei echten Non-Audio Files.~~
   (done: ffprobe check + error stats + auto-deny non-audio)
2) ~~PDF-Extraction resilient machen: bei kaputten PDFs (ToUnicode/FontBBox/Stroke-Color)
   auf pdftotext oder OCR fallback, inkl. per-file Error-Tracking/Report.~~
   (done: pdfminer -> pdftotext -> ocrmypdf + extract_errors.jsonl)
3) ~~faster-whisper batch_size sauber handhaben: Support einmalig pruefen (Signature/Version),
   batch_size nur senden wenn unterstuetzt, Auto-Tune entsprechend anpassen oder Version pinnen.~~
   (done: support gating + tuner updates)
4) B4 Dataset-Lineage + Versionierung starten.
5) USB Deploy: deferred (repository-based install is documented; local screen
   install planned).

## Aktuelle Kurz-ToDo (neu, Weekly Limit):
9) ~~Pro-Quelle Teaching-Units: pro Datei eigene Teaching-Units-Datei, inkl. Zitat/Original-Auszug
   + Vollstaendigkeits-Report (top-to-bottom, keine Luecken).~~ (done)
10) ~~Code-/Script-Analyse erweitern (weitere Sprachen, kontextbewahrendes Chunking).~~ (done)
11) ~~Pipeline-Qualitaetsreport: Coverage + fehlende/geskipte Quellen klar listen.~~ (done)
12) ~~Transcribe-Qualitaet fuer Video: garbled retry + Resume-Code bestaetigen.~~
    (done: synthetischer 4,1-s-MP4-Smoke mit ffmpeg/ffprobe/espeak-ng,
    faster-whisper tiny, Audio-Preextract und per-record
    `transcript_quality`; niedrige Decoder-Konfidenz wird als Review markiert,
    nicht als semantisch korrekt behauptet.)
13) ~~Audit aller Netzwerkpfade ausserhalb der Pipeline (mistral_download, model_manager,
    refine_teaching_units, custom-llm-lab LLM-Skripte) + Access Guard/Policy.~~ (done: A2.4)
14) ~~Localhost-Policy fuer unterstuetzte HTTP-Backends klar definieren (explizite Zustimmung + Logging).~~ (done: A2.5; Ollama excluded)
15) ~~Auto-Install in batch_curation (apt/pip) nur explizit + Security-Log.~~ (done: A2.6)

## Minimaler Ausfuehrungsplan (Reihenfolge)
1) A1 Pipeline Reliability + A3 Observability (Stabilitaet zuerst).
2) A2 Security Gates (alle Netzwerkpfade unter Kontrolle).
3) A4 LLM-Interface KB-Profile + A7 UI/UX (Bedienung + Wissen).
4) A6 Jetson GPU-Only + Benchmarking (Deploy-Readiness).
5) A5 Training-Engine Adapter (Unsloth/Transformers/NeMo).
