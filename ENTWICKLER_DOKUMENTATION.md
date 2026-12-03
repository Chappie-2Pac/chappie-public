# Entwickler-Dokumentation (Chappie)

## Projektstruktur
- `chappie_core/`: Core, Config, Constraints, Lifecycle, Model-Manager
- `memory/`: STM/MTM/LTM, Memory-Manager, Persistence
- `reasoning/`: Reasoning-Module, RKC-Logik
- `interfaces/`: CLI, LLM-Adapter, STT/TTS Interfaces
- `workflows/`: Workflow-Basis + RKC + Pipeline-Orchestrierung
- `scripts/`: Einstiegspunkte und Tools
- `tests/`: Pytest-Suite
- `CHAPPIE_LOGIC.md`: Architektur + Modul-Zusammenspiel (kompakt + detailliert)

## Laufzeit-Entrypoint
Der einzige Benutzer-Startpunkt ist:
`python scripts/run_chappie_tmux.py -- --mode <mode>`.
Der Launcher erstellt die zweispaltige Tmux-Oberflaeche und ruft intern
`scripts/run_chappie.py` auf. Direkte Aufrufe des Dispatchers sind keine
zweite dokumentierte Startvariante.

## Entwicklungs-Setup
```
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
```

Optional:
```
pip install -e .[llm,speech]
```

Der normale Bootstrap installiert keine GPU-schweren LLM-Pakete. Für eine
vollständige lokale Qwen-/Transformers-Entwicklung wird stattdessen
`python scripts/bootstrap_chappie.py --pip-extra llm` verwendet.

Der normale Bootstrap installiert außerdem Cargo/Rustc (wenn der
Systempaketmanager verfügbar ist), lädt die gelockten Crates und baut die
beiden Rust-Engines mit `--locked --offline` nach dem Fetch. `--skip-rust` ist
der bewusst explizite Ausnahmefall.
Die gelockten Crates benötigen Cargo/Rustc 1.75 oder neuer; beide Lockfiles
bleiben im Cargo-v3-Format fuer kompatible LTS-Distributionen. Alle
`--pip-args` werden auf Basis-, Upgrade- und optionale Extra-Installationen
angewandt. Ohne explizite Cache-Option ergänzt Bootstrap `--no-cache-dir`, um
bei GPU-schweren Extras keinen unbemerkten Cache-Verbrauch zu erzeugen; für
einen bewusst verwalteten Offline-Wheel-Cache kann `--pip-args "--cache-dir
/pfad/zum/cache"` gesetzt werden. Vor der Installation prüft Bootstrap die
freien GiB auf Venv- und temporärem Dateisystem und blockiert bei zu wenig
Platz; `--allow-low-disk` bleibt ein expliziter unsicherer Test-Override.
`CARGO_TARGET_DIR` wird von Bootstrap, Pipeline und Diagnostics gemeinsam
aufgeloest; fehlt eine Standard-Rust-Engine, meldet Diagnostics einen Fehler
statt den Zustand als gesund zu verschleiern.

Llama.cpp ist ein separates, optionales lokales Backend:
```
python scripts/install_llama_cpp.py --variant cpu
pip install -e ".[llama]"
```
Der Installer legt die versionierte CLI in `.venv/bin` ab und verifiziert den
Download. CUDA bleibt eine explizite Plattformentscheidung; es gibt keinen
stillen CPU-Fallback.

## Config Loader
- JSON/YAML via `--config`
- Env-Overrides mit `CHAPPIE__` und `__` als Trenner
- YAML benoetigt PyYAML

## Tests
```
pytest
```
Schnelllauf:
```
pytest tests/test_memory.py tests/test_reasoning.py
```
Interaktive Suite:
```
python scripts/test_suite.py
```

## Coding Style
- Python 3.10+
- Formatter: `black` (line-length 100)
- Lint: `ruff` (E,F,I; E501 ignoriert)

## Core-Designprinzipien
- Keine Autonomie, keine externen Aktionen ohne User.
- Constraints sind hart (siehe `chappie_core/constraints.py`).
- Konfiguration ist immutable (nur Lesen).
- Artefakte sind persistiert und nachvollziehbar.

## Wichtige Komponenten
### Core
- `ChappieCore` initialisiert Config, Constraints, Memory, Interfaces.
- `ExecutionPipeline` verbindet Constraints, Reasoning, Artefakte und Memory
  (Contract: `CHAPPIE_EXECUTION_CONTRACT.md`).
- Execution-Artefakte: `execution_plan`, `execution_summary` in `storage/artifacts/`.
- `LifecycleManager` steuert Startup/Shutdown.
- Profile: `chappie_core/profiles.py` (z.B. `jetson-orin-nano`)

### Memory
- `MemoryManager` orchestriert STM/MTM/LTM.
- `MemoryRecord.metadata["rkc"]` speichert Curation-Entscheidungen.

### Workflows
Neue Workflows erben von `WorkflowBase` und implementieren `step()`.
- `RKCCurationWorkflow`: minimaler Curation-Flow
- `DataCurationPipeline`: Orchestrierung externer Curations-Skripte
Lite-Mode kann jetzt Teaching-Units offline erzeugen:
`scripts/build_teaching_units.py` (Markdown/TXT -> JSONL).
Example-Workflows liegen in `workflows/examples/` und koennen per
`python scripts/run_chappie_tmux.py -- --mode workflow` ausgefuehrt werden
(PyYAML erforderlich). Unterstuetzte Actions im Runner:
`analyze.structure`, `analyze.modules`, `analyze.architecture`,
`analyze.subsystem`, `verify.constraints`, `document.generate`.
Workflow-Artefakte werden zusaetzlich in `storage/artifacts/` registriert,
Versionen unter `storage/artifacts/workflow_versions.json`.
Validierung ohne Ausfuehrung: `python scripts/run_chappie_tmux.py -- --mode workflow --workflow-validate-only`.
Pipeline Status/Resume:
- `pipeline_manifest.json` wird pro Step gecheckpointet.
- `pipeline_status.json` liefert Live-Snapshots (aktueller Step/Status).
- Auto-Resume greift, wenn `--pipeline-run-id` ein Manifest hat (abschaltbar via `--pipeline-no-auto-resume`).

### Interfaces
- `llm_factory.build_llm()` erzeugt LLMs je nach `LLMConfig`.
- `llama_cpp_llm.py` fuer GGUF/Jetson.
- `tts_factory.build_tts()` erzeugt TTS-Backends (`piper`, `espeak`, `command`).
- `chappie_core/llm_interface.py` stellt einen deterministischen Template-Flow bereit
  (kein externes LLM; Logging via `human_summary.log`).

### Security / Integrity
- `chappie_core/access_guard.py` (Passphrase, derived Mode, Session/Persistent).
- `chappie_core/access_guard_ca.py` (AG-CA: Certs + Trust + Revocation).
- `chappie_core/network_policy.py` (URL/Host/Port Policy; blockt unsichere URLs).
- `chappie_core/module_integrity.py` (Modul-Hash-Ledger + Verify/Restore).
- `chappie_core/log_router.py` (Human/Security-Logs).

### Todo Runner
- `scripts/chappie_todo.py` fuehrt Task-Listen aus (parallel + GPU-aware).
- Plan: `storage/todo/pipeline_todo.json`, Logs: `storage/todo/logs/`.

### Jetson Deploy Tools
- `scripts/jetson_deploy.py` erstellt Deploy-Plaene und synchronisiert per rsync/ssh.
- Transport: `--transport local` erlaubt USB/Local Copy ohne SSH.
- `scripts/hub_policy_check.py` prueft lokale Socket/Firewall-Policy fuer den Hub.

### Hub (Multi-Device)
- Server: `scripts/chappie_hub.py` (Token + Access Guard CA Pflicht).
- Client: `scripts/hub_client.py` (Network Policy + Access Guard Gate).
- Pairing: `scripts/hub_pair_device.py` (request/approve/import).
- Default-Settings: `hub_client_host`, `hub_client_port`, `hub_client_token`,
  `hub_client_cert`, `hub_client_scheme`, `hub_client_timeout`.
- Trust-Updates: `run_chappie.py --mode access-guard-ca --ca-action trust`
  mit `--ca-trust-score` oder `--ca-trust-delta`.
- Pairing-Dateien: `storage/hub/pair_requests/` und `storage/hub/pair_certs/`.

### LLM Function Roadmap (current)
- Deterministic layer: `chappie_core/llm_interface.py` (template-only, traceable).
- Knowledge base: `chappie_core/llm_knowledge_base.py` (JSONL loader + search).
- Training tool: `scripts/chappie_llm_train.py` (teaching_units.jsonl -> KB).
- Next: RKC dictionary + templates for a deterministic chat layer (no model).
- Optional hybrid: gated LLM augmentation (Access Guard scopes + network policy).

### Custom Search Engine (design outline)
- Ziel: unify Search-Provider (SearxNG, DuckDuckGo, qBittorrent, qBittorrent CLI, Archie, FTP, Veronica, Gopher, lokale Indizes).
- Adapter-Layer: Provider liefern normalisierte Records (title/url/score/source/metadata).
- Query-Expansion: Keywords aus RKC + Pipeline-Kontext + Teaching-Units.
- Scoring: Term-Overlap, Source-Trust, Recency, Format-Quality, Dedup.
- Cache: Pipeline-Workspace + optional global Cache (kein Netzwerk ohne Access Guard).
- Scaffold: `chappie_core/search_engine.py` (Provider-Registry + Policy-Filter).
- Provider: `chappie_core/search_providers.py` (SearxNG Provider mit Policy-Gate; Pipeline nutzt ihn fuer SearxNG).
- Seed-Hosts: FTP/Gopher koennen per `ftp_seed_hosts`/`gopher_seed_hosts` in settings vorkonfiguriert werden.

Access Guard Recovery (kurz):
- Rekey nach Code-Aenderungen: `CHAPPIE_ACCESS_REKEY=1` oder `access_guard_allow_rekey=true` (settings).
- Bei Fingerprint-Mismatch: Access Guard faellt auf Session + Localhost-only zurueck.
- Nach Rekey: Chappie neu starten, damit Netzpolicy wieder normal greift.
- Security: Network-Policy + AG-CA Scopes (blockt unzul. Hosts/Ports).

## Pipeline-Integration (Custom LLM Lab)
Standard ist Lite-Mode ohne externes Repo. Fuer den vollen Ablauf:
`python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-full`.
Der Full-Mode verwendet den integrierten `custom-llm-lab/data_curator`-Baum;
`--pipeline-curator-root` ist nur fuer ein ausdruecklich angegebenes
alternatives Curator-Verzeichnis vorgesehen. Voraussetzung ist `duckdb` im
venv. Die Teaching-Unit-
Erzeugung bleibt auch im Full-Mode standardmaessig deterministisch und nutzt
keinen versteckten Ollama-Aufruf. Ollama ist keine 1.0-Voraussetzung und kein
unterstuetzter Provider. Die historischen Ollama-Extractor-Dateien bleiben
nur im privaten Checkout als Archivspur und werden vom Public-Exporter
ausgeschlossen. Der produktive Full-Mode verwendet den deterministischen
Builder.
Python 3.11 empfohlen (falls `datetime.UTC` verwendet wird).
Sie erzeugt Outputs in `storage/pipelines/<run_id>/` und speichert
Artefakte in `storage/artifacts/`.
Playbook: `CURATION_PLAYBOOK.md`.
Run-Defaults (Workflow/Pipeline): `storage/settings.json` -> `workflow_defaults` / `pipeline_defaults`.
Interaktive Runs zeigen Settings vor Start (`--no-run-settings` zum Ueberspringen).
Pipeline-Quelle kann als Default gesetzt werden (`pipeline_defaults.pipeline_source`).
Teach-Quality Defaults: `pipeline_defaults.teach_quality` und `pipeline_defaults.teach_quality_preset`.
Der interne Teach-Quality-Gate ist fail-closed: bei null akzeptierten Units
bricht `export_ready` ab, damit keine ungefilterten Einheiten als Trainingsdaten
ausgegeben werden. Der ausschliesslich diagnostische Override
`--pipeline-teach-quality-allow-fallback` muss bewusst gesetzt sein und wird
in den Laufstatistiken als `fallback_used` festgehalten.
Download-Cap:
- `pipeline_defaults.download_max_bytes` (0 = unlimited) wirkt auf HTTP-Downloads und Magnet-Backends.

Builder (TUI):
- `scripts/pipeline_builder.py`: interaktive Pipeline-Presets + Auto-Preflight.
- `scripts/workflow_builder.py`: Workflow-Auswahl + Validate-Only Preflight.
- `scripts/template_packager.py`: Presets validieren/bundlen (JSON-Export).
- Dataset Explorer: `scripts/dataset_explorer.py` oder `--mode dataset-explorer`
  (TTY zeigt eine TUI-Ansicht, JSON mit `--dataset-explorer-json`).

Connectors:
- `scripts/connectors.py` fuehrt Connectoren aus (filewatch/chatlog/webhook/web_search/torrent/email).
- Config: `storage/connectors.json` (Connector-Name -> Config).

Wichtige Schritte:
- `scan` -> `classify` -> `verify` -> `build` -> `transcribe` -> `extract`
- `chunk` -> `dedup` -> `teach` -> `init_db` -> `ingest_units` -> `export_ready`
- optional `wrap` + `train`
Scan-Tool:
- `custom-llm-lab/data_curator/scan.py` nutzt `--root/--output` (oder `CHAPPIE_SCAN_ROOT`/`CHAPPIE_SCAN_OUTPUT`)
  statt festem `~/Downloads` (Default jetzt `storage/inbox`).
- Fuer grosse Ordner: `scripts/batch_curation.py` staged in Batches (copy/move) nach `storage/inbox`.

Transkription:
- Script: `scripts/transcribe_media.py`
- Engines: `whisper`, `faster-whisper`, `vosk`
- Vosk braucht ein lokales Modell (`--pipeline-transcribe-model` oder `VOSK_MODEL_PATH`)
- OCR fuer PDFs: `ocrmypdf` + tesseract
- Optionaler GPU-OCR: `--pipeline-transcribe-ocr-engine easyocr` (benoetigt `easyocr` + `pdftoppm`)
- Text/HTML/JSON werden direkt gelesen (kein OCR/ASR noetig).
- Auto-Language + Routing: `--pipeline-transcribe-auto-language` und
  `--pipeline-transcribe-language-map` (JSON Mapping).
- Performance-Preset: `--pipeline-performance-preset` (balanced/max-performance/auto).
  Auto nutzt per-file Transcribe-Ausgabe bei grossen Runs (Schwelle via
  `--pipeline-performance-large-threshold`).
- Auto-Denylist: `--pipeline-auto-deny` (default on, `--pipeline-no-auto-deny` zum Abschalten) baut aus `scan_index.jsonl` jede MP4-Datei einmal mit `ffprobe` um fehlerhafte Streams zu erkennen und schreibt `transcribe_denylist.txt`. Zusaetzliche Keyword-Patterns kannst du bei Bedarf via `--pipeline-fast-transcribe-deny-keywords` liefern.
- Auto-Tuning: `--pipeline-transcribe-auto-tune` passt faster-whisper batch/beam/cpu entsprechend der GPU und liefert mehr Durchsatz ohne manuelle Anpassungen.
- Fast-Transcribe Preextract: `--pipeline-fast-transcribe-preextract` (ffmpeg Audio-Demux parallel, optional `--pipeline-fast-transcribe-preextract-hwaccel cuda` und `--pipeline-fast-transcribe-preextract-workers`).
- Per-file Output schreibt nach `transcribed_text/` und wird fuer Downstream in
  `transcribed_text_merged.jsonl` zusammengefuehrt.
- Benchmarking: `scripts/pipeline_speed_benchmark.py` orchestriert eine große Allowlist mit `max-performance`, Progression, Auto-Deny, Auto-Tuning (und ggf. Preextract) und protokolliert die Werte nach `storage/benchmarks/pipeline_speed.jsonl`; `--stop-after transcribe` kuerzt auf den Durchsatztest. Zur Analyse und Feinanpassung nutzt `scripts/throughput_tuner.py --summary storage/pipelines/<run_id>/pipeline_summary.json`. Vor einem Benchmark hilft `scripts/build_media_denylist.py` beim Vorfilter der Medien.
- Code-Analyse: `extract_content.py` akzeptiert Code/Config-Dateien (z.B. .py/.js/.ts/.go/.rs/.c/.cpp/.java/.sh/.sql/.yaml/.json) und `clean_and_chunk.py` nutzt line-basiertes Chunking mit Overlap fuer Kontext. Steuerbar via `--pipeline-code-max-lines` / `--pipeline-code-overlap-lines`.

Teach-LLM Refinement:
- `scripts/refine_teaching_units.py` verwendet standardmaessig strikte Quote-Validierung (mind. ein direkter Auszug aus `source_excerpt`).
- `scripts/audit_teaching_units.py` prueft einen breiten Quellenbestand auf
  emittierte/uebersprungene Quellen, Provenienz und strukturelle Qualitaet und
  schreibt eine deterministische Stichprobe fuer die menschliche Abnahme;
  `--manual-review <review.json>` verknuepft explizite Rubrik-Entscheidungen
  mit stabilen Unit-IDs.
- Pipeline-Flags: `--pipeline-teach-llm-require-quote`, `--pipeline-teach-llm-quote-min-words`, `--pipeline-teach-llm-max-retries`.

Scan-Filter + Inbox:
- Allow/Deny-Listen: `--pipeline-allow` / `--pipeline-deny` (oder File-Listen).
- Inbox-Only: `--pipeline-inbox <pfad>` + `--pipeline-inbox-only`.
- Staging-Tool: `scripts/curation_inbox.py`.
- Cleanup-Tool: `scripts/cleanup_sources.py` (nur mit `--confirm`).
- Auto-Batch fuer grosse Quellen: `run_chappie.py --mode llm-pipeline` scannt lokale Quellen
  und nutzt ab Schwelle automatisch `scripts/batch_curation.py`.
  Settings: `pipeline_defaults.auto_batch`, `auto_batch_threshold_gb`, `auto_batch_target_gb`,
  `auto_batch_inbox_root`, `auto_batch_mode`, `auto_batch_max_batches`.

Review-Tool:
- `scripts/review_classification.py` fuer interaktives Review von `classified.jsonl`

Quality-Gate:
- `scripts/quality_gate.py` fuer Filter + Statistik
- Bei Builder-Units prueft es zusätzlich Quellenabdeckung und exakte
  Extractive-Fidelity; `--min-source-coverage` steuert die Review-Schwelle.
- `scripts/build_teaching_units.py` entfernt nur führende UTF-8-BOMs. NUL- oder
  Replacement-Zeichen führen zur Quarantäne vor dem Chunking und werden im
  automatisch erzeugten `*.source-report.json` dokumentiert; identische
  Quellenbytes werden standardmäßig nur einmal verarbeitet.
- Optional: Dataset-Keywords fuer Quality-Filter (z.B. `--pipeline-quality-keywords-from-dataset`,
  Field via `--pipeline-quality-keyword-field`, Min-Hits via `--pipeline-quality-keyword-min-hits`).
- Helper: `scripts/add_dataset_keywords.py` erzeugt Keyword-Listen fuer JSONL-Datasets.

Dataset-Manifest:
- `dataset_manifest.json` im Workspace, inkl. Hashes (Limit via `--pipeline-manifest-hash-limit`)
- `pipeline_quality_report.json` (Coverage + fehlende/geskipte Quellen pro Step)

- Dataset-Versionierung:
- `dataset_version.json` pro Run, inkl. Lineage und Diff zur vorherigen Version.
- Die `lineage_id` wird von `chappie_core.lineage.compute_lineage_id` erzeugt, einem deterministischen SHA256-Hash, der JSON-Key-Umsortierungen unberuecksichtigt (`tests/test_lineage.py` prueft das).
- `storage/dataset_versions.jsonl` dient als schneller Index mit `run_id`, `lineage_id`, Hash, Groesse und Pfad, damit Auditoren die Lineage-Historie ohne kompletten Workspace-Zugriff überblicken koennen.
- Die `lineage_id` stammt aus `chappie_core.lineage.compute_lineage_id`, einem deterministischen SHA-256-Hash über die Basisdaten, der sogar dann stabil bleibt, wenn JSON-Schlüssel anders sortiert sind (`tests/test_lineage.py` prüft das).

- Model-Registry:
- `storage/models/registry.json` wird beim `train`-Schritt mit Metadaten und
-  Report-Referenzen erweitert.
- `python scripts/run_chappie_tmux.py -- --mode model-registry` zeigt Eintraege.
- Filter: `--registry-limit`, `--registry-run-id`, `--registry-model-id`, `--registry-nonzero`, `--registry-path`.
- Wichtig: Jedes Training registriert neben `model_id`/`output_dir` auch `dataset_version` und `lineage_id`, die auf `storage/pipelines/<run_id>/dataset_version.json` zeigen. Die neue `storage/run_model_index.jsonl` kombiniert Run → Dataset-Version → Model/Engine → Report, und `scripts/run_model_index.py` kann diese Verknüpfung schnell darstellen.

Evaluation:
- `eval_report.json` via `--pipeline-evaluate` fuer Statistik/Sprachenverteilung.

Lite-Mode:
- `--pipeline-lite` fuehrt nur interne Schritte aus (ohne `custom-llm-lab`).
- Lite-Mode setzt `scripts/train_stub.py`, sofern kein eigenes Train-Script gesetzt ist.
  Fuer echtes Training im Lite-Mode: `--pipeline-train-real`.
- Lite-Mode erzeugt `teaching_units.jsonl` und `training_ready_units.jsonl` aus lokalen Quellen,
  falls keine externen Curator-Skripte vorhanden sind.
- Pro Quelle werden Teaching-Units nach `teaching_units_by_source/` aufgeteilt, plus
  `teaching_units_completeness.json` fuer die Vollstaendigkeit (refined Varianten analog).
- Optionaler LLM-Refiner: `scripts/refine_teaching_units.py` (aktivierbar via `--pipeline-teach-llm`, `--pipeline-teach-llm-max-output-chars`).
- Teaching-Quality-Gate: `--pipeline-teach-quality` erzeugt `teaching_units_quality.jsonl`.
- Curriculum-Ordering: `--pipeline-curriculum` sortiert `training_ready_units.jsonl` und
  schreibt `curriculum_index.json`.

Stub-Training:
- `--pipeline-train-stub` erzeugt einen Trainingsplatzhalter ohne Dependencies.

Chat Log Units:
- `scripts/chatlog_to_units.py` erzeugt training-ready JSONL aus Chat-Logs.
- CLI und `batch_curation.py` normalisieren doppelte `--pipeline-train-arg`/`--train-arg`-Token jetzt zu `--pipeline-train-arg=...`, damit jede Zeichenkette (auch solche die mit `--` anfangen) sauber in die Unsloth-/Transformers-Adapter wandert und `argparse` keine `expected one argument`-Fehler wirft.

Diagnostics:
- `--mode memory-stats` und `--mode artifacts` in `scripts/run_chappie.py`
- `--mode overview` zeigt Docs, Registry und letzte Pipeline-Runs (optional: `--overview-save`).

## TTS / Voice Profiles
- Profile-CLI: `scripts/tts_profiles.py` (create/list/show/speak)
- Profiles liegen standardmaessig in `storage/voice_profiles/`

## CLI Assistant
- Wizard: `scripts/chappie_assistant.py`
- CLI-Trigger: im `ChappieCLI` kann `assistant` eingegeben werden.

## Beitragshinweise
- Keine Logik in `config.py`.
- Keine Auto-Aktionen ohne Userbestaetigung.
- Tests aktualisieren, wenn Verhalten geaendert wird.
