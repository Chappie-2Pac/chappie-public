# Projekt-Dokumentation: Chappie

## Kurzbeschreibung
Chappie ist ein nicht-autonomes, reflexives KI-Kernsystem, das beim Entwurf,
Vergleich und bei der Verbesserung technischer Systeme unterstuetzt. Es ist
kein Agent und trifft keine Entscheidungen mit externer Wirkung.

## Ziele
- Strukturieren komplexer Aufgaben
- Vergleich von Modulen/Varianten (A/B -> C)
- Reflexive Wissensspeicherung
- Transparente, nachvollziehbare Entscheidungen

## Chappie 10/10 Manifest (Vision)
- Deterministisch per Default, hybrid nur explizit und auditiert.
- Provenance-first: jede Einheit kennt Quelle, Lizenz, Transformationskette, Quality.
- Messbare Verbesserungen: A/B-Eval, Coverage-Reports, Regression-Alarme.
- Edge-first Performance: Auto-Tuning pro GPU (Desktop bis Jetson).
- Trust-by-design: Capability-Gates, signed Builds, Non-Military Enforcement.
- Modulare Deploys: nur die benoetigten Module ausliefern.
- Community-Flywheel: opt-in, rights-clean Contributions.
Volltext: `CHAPPIE_10_10_MANIFEST.md`
Strategie: `CHAPPIE_DOMINANCE_BLUEPRINT.md`

## Nicht-Ziele
- Keine Autonomie oder Selbstmodifikation
- Kein eigenstaendiges Handeln
- Keine externen Aktionen ohne User

## Architekturueberblick
- **Core** (`chappie_core/`): Initialisierung, Lifecycle, Constraints
- **ExecutionPipeline** (`chappie_core/execution_pipeline.py`): deterministische Ausfuehrung,
  Artefakte + Memory pro Request
- **Memory** (`memory/`): STM/MTM/LTM + kontrollierte Uebergaenge
- **Reasoning** (`reasoning/`): Planer, Verifier, Decomposition
- **Interfaces** (`interfaces/`): CLI + LLM/STT/TTS Adapter
- **Workflows** (`workflows/`): strukturierte Prozessablaeufe
- **Artifacts** (`artifacts/`): versionierte, nachvollziehbare Outputs
- **Architektur-Details**: `CHAPPIE_LOGIC.md` (Schichten, Modul-Zusammenspiel, Datenfluss)

## Datenfluss (vereinfacht)
Input -> Constraints -> Reasoning/Workflow -> ExecutionPipeline -> Memory -> Artifact

## RKC (Reflexive Knowledge Curriculum)
RKC bewertet Wissenseinheiten und protokolliert Entscheidungen im Memory.
Policy und Schwellenwerte liegen in `ChappieConfig.rkc`.
Workflow: `workflows/rkc_curation.py`.

## Workflow-Runner (Example-Workflows)
Example-Workflows in `workflows/examples/` koennen per
`python scripts/run_chappie_tmux.py -- --mode workflow` ausgefuehrt werden
(PyYAML erforderlich; der Tmux-Launcher reicht den Modus an den internen
Dispatcher weiter).
Ausgaben werden als Markdown in das Workflow-Zielverzeichnis geschrieben und
zusaetzlich als Artefakte in `storage/artifacts/` registriert
(Versionen unter `storage/artifacts/workflow_versions.json`).

## LLM-Unterstuetzung
Zwei Modi:
- `transformers` (lokal, optional)
- `llama_cpp` (GGUF, empfohlen fuer Jetson)
Download via `scripts/run_chappie_tmux.py -- --mode llm-download`.
Profile: `--profile jetson-orin-nano` setzt Jetson-Defaults.
Einmalige Jetson-Abfrage: Beim ersten Start ohne Profil speichert Chappie die
Antwort in `storage/settings.json`.

## Datenpipeline (Custom LLM Lab)
Standard ist Lite-Mode (interne Schritte). Fuer den vollen Ablauf:
`python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-full`.
Optional integriert die Pipeline externe Curations-Skripte fuer:
- Scanning, Klassifikation, Extraktion, Chunking, Dedup
- Teaching-Unit-Extraktion und Export fuer Training
- Optionales Unsloth-Training
Modus: `scripts/run_chappie_tmux.py -- --mode llm-pipeline`.
Projekt-Overview:
`scripts/run_chappie_tmux.py -- --mode overview` (optional: `--overview-save`).
Log-Report:
`scripts/run_chappie_tmux.py -- --mode log-report` (liest pipeline_events.jsonl + fatal_errors.jsonl).
Dataset Explorer:
`scripts/run_chappie_tmux.py -- --mode dataset-explorer --dataset-explorer-run-id <run_id>`
(TTY zeigt eine TUI-Ansicht; JSON mit `--dataset-explorer-json`).
GPU:
- Default: GPU erforderlich (ohne `--allow-cpu`).

Optionaler Schritt:
- `transcribe`: Audio/Video-Transkription und PDF-OCR (whisper/faster-whisper/vosk + ocrmypdf)
- `quality`: Filter + Statistik fuer Trainingsdaten
- `manifest`: Quellen- und Hash-Manifest (Provenienz)
- `pipeline_status.json`: Live-Status pro Run (aktueller Step/Status)
- Auto-Resume: wenn `--pipeline-run-id` ein Manifest hat (abschaltbar via `--pipeline-no-auto-resume`)
- Download-Cap: `--pipeline-download-max-bytes 0` deaktiviert das Limit (default 50MB)
- `dataset_version`: Lineage + Diff pro Run
- `evaluate`: Statistik-Report (`eval_report.json`)
- `scan-filter`: Allow/Deny-Listen fuer Quellen
- `inbox`: gezielte Curation uebers Inbox-Verzeichnis
- `cleanup`: optionales Loeschen per Inbox-Manifest (`scripts/cleanup_sources.py`)
Model-Registry:
- `storage/models/registry.json` protokolliert Trainingsruns mit Report-Referenzen.
Registry anzeigen:
- `python scripts/run_chappie_tmux.py -- --mode model-registry`
Filter optional:
- `--registry-limit`, `--registry-run-id`, `--registry-model-id`, `--registry-nonzero`, `--registry-path`
Lite-Mode:
- `--pipeline-lite` laesst die externen Curator-Skripte aus.
Stub-Training:
- `--pipeline-train-stub` erzeugt einen Platzhalter, wenn Trainingsdeps fehlen.
Run-Defaults:
- `storage/settings.json` -> `workflow_defaults` / `pipeline_defaults` fuer interaktive Runs.
- Interaktive Starts zeigen die Settings vor Run (abschaltbar mit `--no-run-settings`).
Preset-Bundles:
- `scripts/template_packager.py` validiert/bundelt Presets als JSON.
Chat Log Units:
- `scripts/chatlog_to_units.py` + `scripts/run_units_pipeline.py` fuer Chat-Historie.
Offline Teaching-Units:
- `scripts/build_teaching_units.py` erzeugt JSONL-Daten aus lokalen Markdown/TXT-Quellen.
Batch-Downloads:
- `scripts/batch_curation.py` staged Downloads in 200er Batches und startet die Pipeline.
  Standard: Kein Auto-Install; nutze `--auto-install` fuer Abhaengigkeiten.
  Transkription + OCR, anschliessendes Loeschen gestagter Dateien
  (Ausnahme: `custom-llm-lab`, abschaltbar) und Loeschen
  verbleibender Inhalte im Source-Ordner nach Abschluss.
Playbook: `CURATION_PLAYBOOK.md`.
  Optional: LLM-Refinement fuer Teaching-Units (`--teach-llm`) und RKC-Gating.

## CLI Assistant
- Wizard fuer Trainings-Pipelines: `scripts/chappie_assistant.py` (interaktiv)

## TTS / Voice Profiles
- TTS-Backends: `piper`, `espeak`, oder `command` (konfigurierbar)
- Profile-CLI: `scripts/tts_profiles.py` (create/list/show/speak)

## Projektstatus
Status: `1.0-alpha`
Fokus: stabiler Core, saubere Memory-Architektur, klare Constraints.
Frontend-LLM ist aktuell deaktiviert (Policy), deterministisches LLM-Interface bleibt aktiv.

## Schwaechen -> Staerken (gezielte Upgrades)
- Komplexitaet -> Presets, sichere Defaults, Single-Command Runs.
- Datenrechte-Risiko -> Provenance + Consent + auditierbare Manifeste.
- Missbrauchspotenzial -> Trust-Service + Capability-Tokens + Non-Military Gates.
- Hardware-Varianz -> Benchmark + Auto-Tuning pro Schritt.
- Reproduzierbarkeit -> Dataset-Versionierung + deterministische Transformationsschritte.
- Onboarding-Reibung -> Guided CLI + Diagnostics + klare Setup-Pfade.

## Namenskonventionen
- Python: `snake_case` fuer Funktionen/Variablen
- Klassen: `CamelCase`
- Module: klare, funktionale Namen (z.B. `memory_manager.py`)

## Roadmap (orientiert an Ordnerstruktur)

Phase 1 (UX + Run-Defaults) - erledigt:
- `chappie_core/`: `workflow_defaults` / `pipeline_defaults` in Settings.
- `interfaces/`: Settings-Menues fuer Verhalten/Faehigkeiten/Features + Runs/Workflows.
- `scripts/`: Pre-Run-Settings in `run_chappie.py`, Test-Suite via `test_suite.py`.
- Docs aktualisiert (README/Benutzer/Entwickler).

Phase 2 (Symbiose Mensch/LLM/Mistral):
- `interfaces/`: gemeinsames Prompt-Layout fuer LLM-Front, Mistral, Booster.
- `memory/`: konsistente Session-Summaries fuer Mensch + LLM.
- `reasoning/`: modul-spezifische Reasoning-Profile.

Phase 3 (Workflow-Module als Bausteine):
- `workflows/`: Registry fuer Module + Settings pro Modul (Auto-UI).
- `interfaces/`: Pre-Run-UI zeigt nur relevante Modul-Optionen.
- `artifacts/`: versionierte Run-Profile.

Phase 4 (Curation + Storage Scale):
- `scripts/`: Chatlog-Import, Downloads-Batches, NVMe-Workspace, sichere Cleanup-Flows.
- `storage/`: klare Pfade fuer Training-Units, Sync zum Jetson.

Phase 5 (Deployment + Sync):
- `scripts/`: Jetson-Deploy, Sync-Tools, Validierung.
- `storage/`: vereinheitlichte Modelle + Registry-Sync.
