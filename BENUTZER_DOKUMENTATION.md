# Benutzer-Dokumentation (Chappie)

## Zweck
Chappie ist ein nicht-autonomes KI-Kernsystem zum Strukturieren, Vergleichen
und Verbessern technischer Systeme. Es trifft keine eigenen Entscheidungen.

## Setup (vollautomatisch)
```
python scripts/bootstrap_chappie.py
```

Für den lokalen Transformers-/Qwen-Pfad zusätzlich:
```
python scripts/bootstrap_chappie.py --pip-extra llm
```

Auf Linux/x86_64 pinnt das `llm`- und `training`-Extra PyTorch bewusst auf
`2.9.1` aus der getesteten CUDA-12.8-Linie. Der Standardpfad
`faster-whisper`/CTranslate2 benötigt die CUDA-12-ABI; eine unbeschränkte
Torch-Version kann sonst bei einer frischen Installation eine CUDA-13-Venv
erzeugen, in der die GPU-Transkription nicht startet.

Der Bootstrap deaktiviert den Pip-Cache standardmäßig, damit eine große
CUDA-/LLM-Installation den freien Speicher nicht unbemerkt doppelt belegt.
Vor dem Anlegen oder Ändern der Venv werden 3 GiB für die Basis, 10 GiB für
`llm`, 12 GiB für `training`, 2 GiB für `llama` und 3 GiB für `speech` auf
Venv- und temporärem Dateisystem geprüft. Mit
`--pip-args "--cache-dir /pfad/zum/cache"` kann ein bewusst gewählter Cache
aktiviert werden; `--allow-low-disk` ist nur ein expliziter unsicherer
Override für begrenzte Testumgebungen.

## Schnellstart (Standard mit Sidecar)
Der einzige Benutzer-Startpunkt fuer alle Chappie-Modi ist der Tmux-Launcher.
Er startet die zweispaltige Oberflaeche mit CLI links und Sidebar rechts und
reicht den gewaehlten Modus an den internen Dispatcher weiter.

```
python scripts/run_chappie_tmux.py -- --mode cli
```
`scripts/run_chappie.py` und `scripts/sidebar_viewer.py` sind interne
Prozesse dieses Startpfads, keine alternativen Benutzer-Entrypoints.

## Einsteiger-Karte (60 Minuten)

Ordnerkarte:
- `chappie_core/`: Core-Logik (Access Guard, Settings, Pipeline Builder, Recovery)
- `interfaces/`: CLI + UI Layer (Startmenue, Sidebar, Status)
- `workflows/`: Pipeline + YAML Workflows
- `scripts/`: Entry Points + Wizards
- `storage/`: Laufzeitdaten (pipelines/logs/llm/todo)
- `custom-llm-lab/`: Externe Curation (nur Full Mode)

Erste Schritte (ohne Internet):
1) `python scripts/diagnostics.py`
2) `python scripts/run_chappie_tmux.py -- --mode cli` und `start` tippen (tmux noetig)
3) `python scripts/run_chappie_tmux.py -- --mode llm-interface --llm-prompt "Status?"`
4) Optional: lokale Pipeline nur mit scan/manifest auf `example_input/`
5) Ergebnisse in `storage/pipelines/<run_id>/` ansehen

Die Diagnose sollte aus der aktiven Venv gestartet werden, z. B.
`.venv/bin/python scripts/diagnostics.py`. `nvidia-smi` beweist nur, dass die
Hardware sichtbar ist; die Diagnose prüft zusätzlich, ob die PyTorch-CUDA-
Laufzeit nutzbar ist. Bei sichtbarer Hardware, aber nicht initialisierbarem
CUDA bleibt der GPU-first-Pfad gesperrt und es wird kein stiller CPU-Fallback
behauptet.

Kurs-Teile (12 Teile):
- siehe `kurs_chappie/` fuer Schritt-fuer-Schritt Doku
Kurs Teil 2 (Advanced, 12 Teile):
- siehe `kurs_chappie_advanced/`
Vollkurs (5 Teile, komplette Referenz):
- siehe `kurs_chappie_complete/`
Praxis-Kurs (6 Projekte):
- siehe `kurs_chappie_projects/`

## 12-teiliger Kurs: IT mit Chappie (Anfaenger bis Profi)

1) Einstieg und Orientierung | Ziel: Verstehen wie Chappie startet und navigiert | Chappie: CLI + Startmenue | Aufgabe: `run_chappie_tmux.py -- --mode cli`, dann `start`
2) Ordnerstruktur und Speicher | Ziel: Wissen wo Outputs landen | Chappie: storage/ | Aufgabe: eine Pipeline laufen lassen und Manifest/Summary finden
3) Sicherer Modus | Ziel: Grundregeln fuer Access Guard | Chappie: Access Guard | Aufgabe: Einstellungen lesen und HTTPS erlauben pruefen
4) Workflows verstehen | Ziel: YAML Workflows nutzen | Chappie: workflow runner | Aufgabe: Beispiel-Workflow ausfuehren und Artifact finden
5) Pipeline Lite | Ziel: lokale Daten kuratieren ohne externe Tools | Chappie: Pipeline lite | Aufgabe: `example_input/` durch scan/manifest schicken
6) Pipeline Full | Ziel: externe Curation verstehen | Chappie: custom-llm-lab | Aufgabe: full-mode Pipeline planen (ohne Download)
7) Harvest Basics | Ziel: Internet-Suche kontrolliert nutzen | Chappie: Harvest Wizard | Aufgabe: Suchbegriff testen, Download auslassen
8) Transcribe + OCR | Ziel: PDFs sauber extrahieren | Chappie: transcribe | Aufgabe: PDF transcribe mit OCR und Ausgabe pruefen
9) Teaching Units | Ziel: Trainingsdaten verstehen | Chappie: teach/quality/eval | Aufgabe: Teaching Units aus Pipeline sammeln
10) Deterministische LLM-Interface | Ziel: KB Antworten nutzen | Chappie: llm-interface | Aufgabe: KB trainieren und Status-Abfrage testen
11) Automatisierung | Ziel: todo runner nutzen | Chappie: chappie_todo | Aufgabe: kleine Todo-Plan Datei ausfuehren
12) Deploy Grundlagen | Ziel: Jetson Vorbereitung verstehen | Chappie: jetson_deploy | Aufgabe: Deploy-Plan erzeugen (print plan)

## Beispiel für einen kompletten Funktionsaufruf

Eine frische, lokale PDF-Transkription startet über den Standard-Launcher;
die Run-ID wird automatisch erzeugt und steht anschließend im Pipeline-
Workspace:

```bash
python3 scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "PDF-Demo" \
  --pipeline-source example_input/Beispiel.pdf \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-ocr-pdf \
  --no-run-settings
```

## Wichtige Modi
### CLI
- Startet die interaktive CLI fuer Analysen und Vergleich.
- Jede Anweisung erzeugt `execution_plan` und `execution_summary` in `storage/artifacts/`.
- Zusaetzlich wird ein Memory-Record (`execution_<id>`) angelegt, wenn Memory-Persistence aktiv ist.
- Default: LLM-Front ist deaktiviert (Policy); CLI startet direkt im Hauptmenue.
- Kurzbefehle: Buchstaben A/B/C/... plus `help`, `help.A`, `llm`, `boost`, `settings`, `preset`, `mistral`, `assistant`, `continue`, `exit`
- Todo-Runner: `to-do` startet `scripts/chappie_todo.py` (parallel, GPU-aware).
- GPU ist Standard; CPU-Fallback nur mit `--allow-cpu`.
- Log-Report: `python scripts/run_chappie_tmux.py -- --mode log-report` (optional: `--log-run-id <id>`).
- Verhalten/Faehigkeiten/Features: im CLI `settings` auswaehlen (z.B. Auto-Boost, Reasoning, Internet-Suche).
- Run/Workflow-Defaults: im `settings`-Menue; interaktive Runs zeigen die Settings vor Start
  (abschaltbar mit `--no-run-settings`).
- UI-Presets: `preset human|llm|balanced` (stellt Ausgabe/Boost/Hilfen ein).
- Pipeline-Shortcut im Startmenue fragt optional, ob der Template-Builder genutzt werden soll.
- Auto-Batch (grosse Ordner): Wenn `--pipeline-source` (oder `--pipeline-inbox`) groesser
  als die Schwelle ist, nutzt Chappie automatisch `scripts/batch_curation.py`.
  Flags: `--pipeline-auto-batch-threshold-gb`, `--pipeline-auto-batch-target-gb`,
  `--pipeline-no-auto-batch`.
- Sidebar als Sidecar: wird automatisch durch `python scripts/run_chappie_tmux.py -- --mode cli`
  gestartet. `scripts/sidebar_viewer.py` ist der interne Prozess im rechten Pane.
- LLM-Front ist derzeit deaktiviert (Policy). Wenn reaktiviert, gelten:
  `orchestrate on/off` (Tool-Calls mit Bestaetigung) und `tools` (Tool-Liste).
  LLM-Front Tool-Calls max (Advanced Mode) steuert die maximale Tool-Loop.
- `exit`/`quit` startet die Shutdown-Sequence mit Bestaetigung.
- Fortsetzen eines offenen Laufs: `continue` oder `python scripts/run_chappie_continue.py`
- Selfdiagnostics laufen einmalig beim Start und werden gespeichert:
  - Logs: `storage/diagnostics/`
  - Status: `storage/diagnostics_state.json`
- Assistant-Wizard nutzt Selfdiagnostics fuer Empfehlungen und zeigt Help-Texte
  (beide in Settings/Advanced abschaltbar).
- LLM-Doctor prueft das LLM-Setup und kann in den Features aktiviert werden:
  - Logs: `storage/llm_doctor/`
  - Status: `storage/llm_doctor_state.json`
  - Der Start-Doctor laedt standardmaessig keine entfernten Modelle. Nutze zuerst
    den expliziten `llm-download`-Modus oder aktiviere `llm_doctor_allow_download`
    bewusst, wenn ein Download beim Doctor gewuenscht ist.
- Access Guard kann im derived Modus laufen (Fingerprint + device_id), siehe `storage/settings.json`.
- Rekey nach Code-Aenderungen: `CHAPPIE_ACCESS_REKEY=1` oder `access_guard_allow_rekey=true`.
- Wenn Access Guard auf Localhost-only faellt: Rekey erlauben und Chappie neu starten.

### Hub (Multi-Device)
- Optionaler Hub-Server fuer remote Jobs und Status.
- Server: `python scripts/chappie_hub.py` (Token wird in `storage/settings.json` gesetzt).
- Client: `python scripts/hub_client.py --action status --host <hub> --token <token> --cert <cert>`
- Pairing (Datei-basiert):
  - Device: `python scripts/hub_pair_device.py --action request --hub-host <hub>`
  - Hub: `python scripts/hub_pair_device.py --action approve --request <file>`
  - Device: `python scripts/hub_pair_device.py --action import --cert <file> --apply-host --apply-port`
- Client Defaults: `hub_client_host`, `hub_client_port`, `hub_client_token`, `hub_client_cert`,
  `hub_client_scheme`, `hub_client_timeout` in `storage/settings.json`.
- Hinweis: Network Policy muss Hub-Host/Port erlauben (private Netze ggf. aktivieren).

### Boost (LLM-Enhancer)
Der Boost-Modus ergaenzt Prompts mit Kontext, um LLM-Schwaechen zu reduzieren
(z.B. Kontext-Limit, Halluzinationen, veraltete Infos).
```
python scripts/run_chappie_tmux.py -- --mode boost --boost-prompt "Installiere Tool X"
```
Optional fuer Web-Suche (SearxNG) in `settings` aktivieren.
Im CLI:
```
boost "Installiere Tool X"
```
Auto-Boost:
- In `settings` aktivieren, dann wird jeder Prompt automatisch geboostet.
- Optional: LLM-Antwort im Advanced Mode aktivieren.
Default: Auto-Boost ist aktiv (kann in `settings` deaktiviert werden).
Kontextquellen (je nach Settings):
- Memory, Systeminfo (OS/Python), Command-Versionen, Git-Status, Artefakte, RKC-Reports
- Lokale Dateien, die im Prompt genannt werden (z.B. `Beispiel.pdf`, PDF-Extraktion via `pdftotext`)
- Optional Web-Suche via SearxNG
Hinweis: SearxNG benoetigt `searx_url` in den Settings.
Boost-Fallback (kleineres Modell, GPU-schonend):
- settings.json: `boost_llm_strategy` = primary|fallback|auto
- settings.json: `boost_llm_model_id`, `boost_llm_quantization`, `boost_llm_max_gpu_memory_gb`
Boost-Answer (CLI):
```
python scripts/run_chappie_tmux.py -- --mode boost --boost-prompt "Installiere Tool X" --boost-answer --boost-use-tools
```
GPU-Limit (falls OOM):
```
python scripts/run_chappie_tmux.py -- --mode boost --boost-prompt "..." --boost-answer --boost-max-gpu-memory 5
```
Token-Limit (falls OOM):
```
python scripts/run_chappie_tmux.py -- --mode boost --boost-prompt "..." --boost-answer --boost-answer-max-tokens 128
```
Prompt-Limit (falls OOM):
```
python scripts/run_chappie_tmux.py -- --mode boost --boost-prompt "..." --boost-answer --boost-answer-max-chars 1200
```

### RKC (Reflexive Knowledge Curriculum)
Kuratiert Wissenseinheiten mit Policy-Checks.
```
python scripts/run_chappie_tmux.py -- --mode rkc --rkc-input data/
python scripts/run_chappie_tmux.py -- --mode rkc --rkc-unit "Short note"
```
Artefakte anzeigen:
```
python scripts/run_chappie_tmux.py -- --mode rkc-artifacts
```

### Workflow (Example-Workflows)
Fuehrt YAML-Workflows aus `workflows/examples/` aus (PyYAML erforderlich).
```
python scripts/run_chappie_tmux.py -- --mode workflow
python scripts/run_chappie_tmux.py -- --mode workflow --workflow-path workflows/examples/01_self_inspection.yaml
python scripts/run_chappie_tmux.py -- --mode workflow --workflow-id module_documentation
python scripts/run_chappie_tmux.py -- --mode workflow --workflow-path workflows/examples/04_llm_summary.yaml
python scripts/run_chappie_tmux.py -- --mode workflow --workflow-path workflows/examples/05_compare_synthesize.yaml
python scripts/run_chappie_tmux.py -- --mode workflow --workflow-output-root storage/artifacts/workflows
python scripts/run_chappie_tmux.py -- --mode workflow --workflow-validate-only
```
Artefakte landen im Workflow-Zielverzeichnis und werden zusaetzlich in
`storage/artifacts/` registriert (Versionen in `storage/artifacts/workflow_versions.json`).
`llm.generate` erstellt LLM-Ausgaben (optional mit Tool-Calls und Memory-Retrieval).

### Workflow Builder (TUI)
Interaktiver Builder fuer YAML-Workflows (Presets + Auto-Preflight):
```
python scripts/workflow_builder.py
```
Der Builder validiert Workflows automatisch und fragt, ob sie gestartet werden sollen.

### Pipeline Builder (TUI)
Interaktiver Builder fuer Pipeline-Presets (Auto-Preflight, Feature-Toggles):
```
python scripts/pipeline_builder.py
```
Der Builder erzeugt einen Pipeline-Plan, zeigt Preset-Aenderungen (Preview),
fuehrt Preflight durch und kann sofort starten.
Optional kannst du zusaetzliche Presets anhaengen (CLI):
```
python scripts/pipeline_builder.py --pipeline-preset accuracy-max,train-unsloth
```

### Dataset Explorer (TUI/CLI)
Uebersicht ueber Coverage/Quality/Eval/Lineage eines Runs:
```
python scripts/run_chappie_tmux.py -- --mode dataset-explorer --dataset-explorer-run-id <run_id>
python scripts/run_chappie_tmux.py -- --mode dataset-explorer --dataset-explorer-latest 1
```
JSON-Ausgabe (optional):
```
python scripts/run_chappie_tmux.py -- --mode dataset-explorer --dataset-explorer-run-id <run_id> --dataset-explorer-json
```

### Connectors (filewatch/chatlog/webhook/web_search/torrent/email)
Connector-Runner fuer Datei- und Netzwerkquellen:
```
python scripts/connectors.py --list
python scripts/connectors.py --connector filewatch --execute
```
Config liegt in `storage/connectors.json` (Connector-Name -> Config). Netzwerk-Connectoren
brauchen Access Guard + Network Policy.

### LLM Download (optional)
```
python scripts/run_chappie_tmux.py -- --mode llm-download \
  --llm-model-id org/model --llm-model-file model.gguf
```
Transformers (Mistral lokal):
```
python scripts/mistral_download.py --model mistral-7b-instruct --set-config
```
Jetson-Profil (Inference):
```
python scripts/run_chappie_tmux.py -- --profile jetson-orin-nano --mode cli
```

Jetson Deploy (Sync):
```
python scripts/jetson_deploy.py --host <JETSON_IP> --user <USER> --print-plan
python scripts/jetson_deploy.py --host <JETSON_IP> --user <USER> --execute
```
Defaults in settings:
- `storage/settings.json` -> `jetson_host`, `jetson_user`, `jetson_port`, `jetson_target_root`.
USB/Local (kein SSH):
```
python scripts/jetson_deploy.py --transport local --target-root /run/media/<user>/USB/chappie --execute
```

### LLM Interface (deterministisch)
Minimaler Template-Output ohne LLM-Backend.
```
python scripts/run_chappie_tmux.py -- --mode llm-interface --llm-prompt "Status?"
```
Optional (pro Run): KB Profil oder Pfad ueberschreiben.
```
python scripts/run_chappie_tmux.py -- --mode llm-interface --llm-prompt "Status?" --llm-kb-profile code
python scripts/run_chappie_tmux.py -- --mode llm-interface --llm-prompt "Status?" --llm-kb-path storage/llm/custom_kb.jsonl
```
Optional: Knowledge-Base fuer bessere Antworten.
```
python scripts/kb_refresh.py --docs --code
```
Aktivieren in `storage/settings.json`:
- `llm_interface_use_kb=true`
- `llm_interface_kb_path=storage/llm/knowledge_base.jsonl`
Optional (Code-KB):
- `llm_interface_kb_path_code=storage/llm/knowledge_base_code.jsonl`
- `llm_interface_kb_profile=code` (oder `docs`)

### Todo Runner (max-performance)
Fuehrt mehrere Pipeline-Tasks parallel aus (GPU bleibt standardmaessig seriell).
```
python scripts/chappie_todo.py --plan storage/todo/pipeline_todo.json --mode max-performance
```

### Diagnose / Uebersicht
Memory-Status:
```
python scripts/run_chappie_tmux.py -- --mode memory-stats
```
Memory-Query (persistierte Records):
```
python scripts/run_chappie_tmux.py -- --mode memory-query --memory-level ltm --memory-text "Jetson"
python scripts/run_chappie_tmux.py -- --mode memory-query --memory-tag design --memory-show-content
python scripts/run_chappie_tmux.py -- --mode memory-query --memory-after 2025-01-01T00:00:00 --memory-sort importance
python scripts/run_chappie_tmux.py -- --mode memory-query --memory-before 2025-12-31T23:59:59 --memory-order asc
```
Artefakte listen:
```
python scripts/run_chappie_tmux.py -- --mode artifacts --artifact-dir storage/artifacts
```
CLI-Assistent:
```
python scripts/chappie_assistant.py
```
Im CLI-Modus kannst du `assistant` tippen, um den Wizard zu starten.
Direkt mit Request:
```
python scripts/chappie_assistant.py --request "Erstelle ein LLM aus Downloads fuer Python/LLM/AI" --yes
```
Optional mit vollem Curator-Flow:
```
python scripts/chappie_assistant.py --request "..." --yes --full
```
Assistant Builder Loop (Spec):
```
python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --print-summary
```
Loop-Iterations:
```
python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --iterations 3 --sleep 60
```
Optional ueber den Haupt-CLI:
```
python scripts/run_chappie_tmux.py -- --mode assistant-builder --assistant-spec assistants/assistant_builder/assistant_spec.json --assistant-print-summary
```
Wizard (Spec-Generator, optional mit Run):
```
python scripts/assistant_wizard.py
```
Schema:
`assistants/assistant_builder/assistant_spec.schema.json`

### LLM Datenpipeline (optional)
Standard ist Lite-Mode (ohne `custom-llm-lab`). Stelle fuer produktive Laeufe
den Quellenordner zuerst selbst zusammen und sortiere ungeeignete oder
unklare Dateien aus. Danach kann `--pipeline-auto-verify` beziehungsweise
`auto allow` die eigene Quellenentscheidung bestaetigen. Fuer einen Full-Run
mit Training muss zusaetzlich `--pipeline-operator-curated` gesetzt werden;
damit wird die Operatorfreigabe des vorsortierten Quellenordners als
Freigabebasis protokolliert. Deterministische Provenienz-, Quellen-, Encoding-,
Kursmeta- und Duplikat-Gates bleiben aktiv; das ist keine automatische
Relevanz- oder Semantikfreigabe fuer beliebige Rohdaten.
Fuer den vollen Ablauf:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-full
```
Lite-Mode PDF-Extraktion nutzt `pdftotext` (Poppler) falls vorhanden.
Assistant Factory (offline, nur lokale Quellen):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Chappie Trainer" \
  --pipeline-source assistants/chappie_trainer \
  --pipeline-allow "*.md" \
  --pipeline-auto-verify \
  --pipeline-train-stub
```
Batch-Downloads (200er Schritte, move, inkl. OCR/Transcribe fuer Audio/Video/PDF/Text/HTML/JSON):
```
python scripts/batch_curation.py --source ~/Downloads --mode move
```
Playbook: `CURATION_PLAYBOOK.md`.
Standard: kein Auto-Install (nutze `--auto-install` fuer Abhaengigkeiten) und loescht
gestagte Dateien nach dem Pipeline-Run (Ausnahme: `custom-llm-lab`).
Danach werden verbleibende Inhalte im Source-Ordner geloescht (ausser `custom-llm-lab`).
Teaching-Units werden standardmaessig qualitaetsgefiltert und als Curriculum sortiert.
Falls du das nicht willst:
```
python scripts/batch_curation.py --source ~/Downloads --mode move --keep-staged --keep-source --no-auto-install --no-teach-quality --no-curriculum
```
Optional (LLM-Refinement + RKC):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --teach-llm --use-rkc
```
Optional (Teach-LLM Quantization):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --teach-llm --teach-llm-quantization 4bit
```
Optional (Teach-LLM GPU-Limit):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --teach-llm --teach-llm-max-gpu-memory 4
```
Optional (Teach-LLM Boost, prompt-tuning ohne externe Quellen):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --teach-llm --teach-llm-boost-mode safe --teach-llm-boost-use-llm
```
Standard: bereits gestagte Dateien werden uebersprungen. Re-Staging erlauben mit:
```
python scripts/batch_curation.py --source ~/Downloads --mode move --no-skip-processed
```
GPU fuer Transkription ist Standard (Override):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --transcribe-device cpu
```
OCR-Engine auf Tesseract (CPU) umstellen:
```
python scripts/batch_curation.py --source ~/Downloads --mode move --ocr-engine tesseract
```
Optional (OCR abschalten, wenn `ocrmypdf` fehlt):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --skip-ocr
```
Optional (lokales Tessdata statt System-Sprachpakete):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --ocr-tessdata-prefix storage/tessdata
```
Optional (echtes Training mit Unsloth):
```
python scripts/batch_curation.py --source ~/Downloads --mode move --train-real --train-model-id mistralai/Mistral-7B-Instruct-v0.3
```
Wenn du einen lokalen Modelpfad angibst (`--train-model-id storage/models/...` oder `/home/...`), prüft Chappie jetzt vor dem Start, ob der Ordner tatsächlich existiert und bricht sauber mit einer Hinweismeldung ab, falls nicht.
Optional kann man vorab Teaching-Units bauen:
```
python scripts/build_teaching_units.py --source assistants/chappie_trainer --output storage/teaching_units.jsonl
```
Der deterministische Builder verwendet standardmaessig 4.000 Zeichen pro
Quellenfenster und 6.000 Zeichen fuer die extraktive Ausgabe. Dadurch werden
laengere Quellen an nachvollziehbaren Grenzen geteilt, statt still abgeschnitten
zu werden. Beide Grenzen koennen mit `--max-input-chars` und
`--max-output-chars` bewusst angepasst werden; abgeschnittene Ausgaben bleiben
als Review-Fall markiert.
Eine frische Installation startet mit den sicheren lokalen Lite-Defaults.
Eine vorhandene `storage/settings.json` kann bewusst ein anderes Preset wie
`accuracy-max,train-unsloth,train-curriculum` aktivieren; solche gespeicherten
Benutzereinstellungen werden nicht überschrieben.
Training-Argumente gibst du mit `--pipeline-train-arg` ein (wiederholbar). Chappie fasst Paare wie `--pipeline-train-arg --seed=42` intern zu `--pipeline-train-arg=--seed=42` zusammen, damit `argparse` nicht über das `--` stolpert. `--pipeline-train-allow-download` gibt dem Training die Erlaubnis, Modelle zu laden.

Semantische Gold-Reviews werden getrennt und fail-closed promotet:
`python scripts/promote_reviewed_units.py --records <quality_filtered.jsonl> --packet <gold_packet.json> --review-a <review_a.json> --review-b <review_b.json> --control-gold <control_gold.json> --output <training_reviewed.jsonl> --report <promotion.json> [--adjudication <adjudication.json>]`.
`control_gold.json` enthält unabhängig festgelegte Solllabels für jede Packet-
Kontrolle und ist an Packet und JSONL gebunden. Die Release-Untergrenze von 220
Packet-Items (200 geprüfte und akzeptierte reale Nicht-Control-Units plus 20
Controls) und Kappa 0,80 kann nicht abgesenkt werden. Einen passenden Pending-
Gold-Packet-Entwurf erzeugt `python scripts/build_teaching_review_packet.py
--input <quality_filtered.jsonl> --output <gold_packet.json> --limit 220
--accepted-only --stratified --control-count 10 --negative-control-count 10`:
200 reale akzeptierte Units, 10 positive akzeptierte Controls und 10 negative
Review-Controls. Die Control-Solllabels werden separat erstellt und nicht vom
Builder übernommen.
Die interaktiven Reviewer verwenden zusätzlich
`--attestation "$CHAPPIE_REVIEW_ATTESTATION_A"` bzw. `..._B`; die Phrase wird
nicht gespeichert und erzeugt eine getrennte Session-Spur.
Der Befehl akzeptiert nur explizit `quality_status=accepted` mit vollständiger
Provenienz und hashgebundener Volltext-Evidenz. Bei jedem Fehler bleibt die
Promotion gesperrt; eine vorhandene Ausgabedatei wird nicht überschrieben.

Pipeline schreibt pro Quelle eigene Teaching-Units-Dateien nach `storage/pipelines/<run_id>/teaching_units_by_source/`
und einen Vollstaendigkeits-Report (`teaching_units_completeness.json`).
Zusaetzlich wird jede Run-Zusammenfassung in `storage/dataset_versions.jsonl` eingetragen, damit man schnell `run_id`, `lineage_id`, SHA256 und Dateigroessen vergleichen kann, ohne jede Pipeline einzeln zu oeffnen; `python scripts/dataset_index.py --latest 5` zeigt die letzten Eintraege sofort.  
Aehnlich dokumentiert `storage/run_model_index.jsonl` die Zuordnung Run→Dataset-Version→Model, und `python scripts/run_model_index.py --latest 5` gibt dazu sofort eine Uebersicht (Filter mit `--run-id`/`--model-id` moeglich).
Zusaetzlich schreibt die Pipeline `pipeline_quality_report.json` (Coverage + fehlende/geskipte Quellen).
Der Vollstaendigkeits-Report enthaelt die jeweilige JSONL-Datei je Quelle.
Optional orchestriert Chappie externe Curations-Skripte in
`./custom-llm-lab/data_curator` (falls vorhanden). Alternativ via `--pipeline-curator-root`.
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Edge AI Notes" \
  --pipeline-source data/ \
  --pipeline-auto-verify
```
Harvest Wizard (Internet-Suche + Download + Pipeline):
- Im CLI: `R` oder `harvest`
- Search-Provider: SearxNG, DuckDuckGo, qBittorrent, Archie, FTP-Auto, FTP, Veronica, Gopher (FTP/Gopher/Veronica brauchen Network-Policy-Freigabe).
- Archie: HTTP-Index, optionaler URL; ohne URL nutzt Chappie Web-Discovery + Seed-Hosts.
- FTP-Links werden beim Download-Schritt automatisch geladen (wenn Downloads aktiv sind).
- Optional: `ftp_seed_hosts` / `gopher_seed_hosts` in `storage/settings.json` setzen, wenn kein Host angegeben wird.
- Seed-Listen (FTP/Gopher/HTTPS): `SEED_HOSTS.md`.
- Search-Module-Config: `search_modules` in `storage/settings.json` (pro Provider `enabled` + Settings).
Keyword-Filter als Vorstufe (Allowlist fuer Pipeline):
```
python scripts/filter_by_keywords.py --source ~/Downloads \
  --keywords "jetson,robot" \
  --allowlist-out storage/filters/allow.txt
```
Offline-Test fuer data_curator (Syntax):
```
python scripts/test_data_curator.py --root ./custom-llm-lab/data_curator
```
Mit Transkription/OCR:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-ocr-pdf
```
Performance-Preset (grosse Runs -> per-file Transcribe-Ausgabe):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe \
  --pipeline-performance-preset auto \
  --pipeline-performance-large-threshold 200
```
Automatisches Tuning (GPU nutzt schnelle fast-whisper Settings, auch ohne max-performance):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe \
  --pipeline-transcribe-auto-tune
```
Parallel Audio-Preextract (ffmpeg, fuer fast transcribe):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe \
  --pipeline-fast-transcribe-preextract \
  --pipeline-fast-transcribe-preextract-hwaccel cuda \
  --pipeline-fast-transcribe-preextract-workers 2
```
Progressive Overlap (lange Steps parallelisieren):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-no-progressive
```
Automatische Denyliste (ffprobe validiert MP4s pro Run):
```
python scripts/build_media_denylist.py --allowlist storage/tmp_video_allowlist_large3.txt --output storage/denylist_auto.txt
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-auto-deny --pipeline-allow-file storage/tmp_video_allowlist_large3.txt
```
Mit `--pipeline-auto-deny` erzeugt die Pipeline jetzt die Allowlist aus `scan_index.jsonl` und schreibt jeden fehlerhaften MP4-Pfad in `transcribe_denylist.txt`, sodass ein separater `build_media_denylist.py`-Aufruf nur noch nötig ist, wenn du die Liste vorher vorbereiten willst. Deaktivieren kannst du das mit `--pipeline-no-auto-deny`.
Fast Transcriber (neuer, GPU-first helper):
```
python scripts/fast_transcriber.py --allowlist storage/tmp_video_allowlist_large3.txt \
  --output-dir storage/transcripts_fast --model-id small --device cuda \
  --compute-type float32 --beam-size 5 --chunk-length 30 --batch-size 3 \
  --preextract-audio --preextract-hwaccel cuda --preextract-workers 2
```
`fast_transcriber.py` keeps faster-whisper busy by chunking media, skipping keyword matches, dropping clearly garbled transcripts, and writing per-file JSON results before any pipeline run; use it to warm-up the GPU + detect/suppress bad inputs (float32 retries are invoked only when necessary). Each result now carries decoder signals under `transcript_quality` (for example `low_avg_logprob`) and marks such records for review rather than claiming semantic correctness. Chappie now runs the fast transcriber automatically (`--pipeline-fast-transcribe`, on by default) before the built-in transcribe step so larger runs reuse the faster pipeline output by default.
Durchsatz-Tuner (summary analysieren, Batch-size / max_chars empfehlen):
```
python scripts/throughput_tuner.py --summary storage/pipelines/<run_id>/pipeline_summary.json
```
Großer Durchsatz-Benchmark:
```
python scripts/pipeline_speed_benchmark.py \
  --transcribe-device cuda \
  --allow-cpu \
  --fast-preextract --fast-preextract-hwaccel cuda --fast-preextract-workers 2 \
  --stop-after transcribe
```

Das Skript baut eine ≥1 GiB Allowlist (default: `~/Downloads/test_daten_mix/`), startet den Pipeline-Run mit `max-performance`, `--pipeline-progressive`, `--pipeline-auto-deny`, `--pipeline-transcribe-auto-tune` und (sofern nicht deaktiviert) Fast-Transcribe Preextract, dann speichert es den Datensatz in `storage/benchmarks/pipeline_speed.jsonl`. Mit `--subset-size`, `--min-bytes` oder `--allowlist-file` kannst du die Medien anpassen; `scripts/build_media_denylist.py` hilft vorab, beschädigte Dateien zu eliminieren.

PDF-Bilder mit Platzhaltern:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "PDF Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-pdf-images
```
Teach-LLM Quantization (GPU-freundlich):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Teach Units" \
  --pipeline-source data/ \
  --pipeline-auto-verify \
  --pipeline-teach-llm --pipeline-teach-llm-provider transformers \
  --pipeline-teach-llm-model-id mistralai/Mistral-7B-Instruct-v0.3 \
  --pipeline-teach-llm-quantization 4bit \
  --pipeline-teach-llm-require-quote --pipeline-teach-llm-max-retries 2 \
  --pipeline-teach-llm-max-output-chars 4000 \
  --pipeline-teach-llm-max-gpu-memory 4
```
Teach-LLM Boost (prompt-tuning ohne externe Quellen):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Teach Units" \
  --pipeline-source data/ \
  --pipeline-auto-verify \
  --pipeline-teach-llm \
  --pipeline-teach-llm-boost-mode safe \
  --pipeline-teach-llm-boost-use-llm
```
OCR ohne System-Sprachpakete:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-ocr-pdf \
  --pipeline-transcribe-ocr-tessdata storage/tessdata
```
Vosk (leichtgewichtig, sprachspezifisch):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Audio Notes" \
  --pipeline-source audio/ \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-engine vosk \
  --pipeline-transcribe-model /pfad/zum/vosk-model-de
```
Auto-Language + Modell-Routing:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Mixed Audio" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-auto-language \
  --pipeline-transcribe-language-map '{"de":{"engine":"vosk","model":"/pfad/de"},"en":{"engine":"vosk","model":"/pfad/en"}}'
```
Inbox (gezieltes Curating):
```
python scripts/curation_inbox.py --source <SOURCE_DIR> --allow "*.pdf" --inbox storage/inbox
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-inbox storage/inbox --pipeline-inbox-only
```

### End-to-End Loop (Template)
Minimaler lokaler Durchlauf (Beispielordner):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Example Loop" \
  --pipeline-source storage/example_run/input \
  --pipeline-allow "*.md" \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-ocr-pdf \
  --pipeline-transcribe-ocr-tessdata storage/tessdata \
  --pipeline-teach-llm --pipeline-teach-llm-provider transformers \
  --pipeline-teach-llm-model-id mistralai/Mistral-7B-Instruct-v0.3 \
  --pipeline-teach-llm-quantization 4bit \
  --pipeline-teach-llm-max-gpu-memory 4 \
  --pipeline-teach-quality --pipeline-teach-quality-preset small --pipeline-curriculum \
  --pipeline-train-stub --pipeline-quality --pipeline-evaluate
```
Pipeline Summary:
Jeder Run schreibt `pipeline_summary.json` im Workspace (auch bei Fehlern).
Zusatz: `pipeline_status.json` zeigt den aktuellen Schritt/Status waehrend des Laufs.
Optional auf STDOUT:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Example Summary" \
  --pipeline-source storage/example_run/input \
  --pipeline-allow "*.md" \
  --pipeline-lite --pipeline-print-summary
```
Cleanup nach Inbox-Run (explizit bestaetigen):
```
python scripts/cleanup_sources.py --manifest storage/inbox/inbox_manifest.json --delete-sources --confirm
```
Allow/Deny Filter beim Scannen:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-source <SOURCE_DIR> \
  --pipeline-allow "*.pdf" --pipeline-deny "*_tmp*"
```
Resume nach Abbruch:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-run-id <id> --pipeline-resume
```
Auto-Resume (wenn Manifest existiert, Standard bei gesetzter run-id):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-run-id <id>
```
Auto-Resume deaktivieren (wenn du bewusst neu starten willst):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-run-id <id> --pipeline-no-auto-resume
```
Download-Cap deaktivieren:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-download-max-bytes 0
```
Review-Tool:
```
python scripts/review_classification.py --workspace storage/pipelines/<id>
```
Quality-Gate:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-quality
```
Der Teaching-Unit-Quality-Gate exportiert standardmaessig niemals den
ungefilterten Datensatz, wenn er alle Einheiten verwirft. Fuer einen bewusst
unsicheren Diagnose-Lauf kann dieses Verhalten explizit aktiviert werden:
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-teach-quality --pipeline-teach-quality-allow-fallback
```
Der Lauf markiert den Fallback in `pipeline_summary.json`; fuer eine
1.0-Abnahme darf dieser Schalter nicht verwendet werden.
Quality-Gate mit Datensatz-Keywords:
```
python scripts/add_dataset_keywords.py --input storage/pipelines/<id>/training_ready_units.jsonl --in-place
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-quality \
  --pipeline-quality-keywords-from-dataset \
  --pipeline-quality-keyword-field keywords \
  --pipeline-quality-keyword-min-hits 1
```
Units mit zu wenigen Keyword-Treffern werden aus dem gefilterten Datensatz
ausgeschlossen. Units ohne Keyword-Metadaten bleiben sichtbar, aber in
`review`, bis die Metadaten ergänzt oder die Unit ausdrücklich geprüft wurde.
Evaluation (Report):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-evaluate
```
Lite-Mode (ohne `custom-llm-lab`):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-lite
```
Hinweis: Lite-Mode nutzt automatisch `scripts/train_stub.py`, sofern kein
Training-Script gesetzt ist.
Stub-Training (ohne Trainings-Abhaengigkeiten):
```
python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-train-stub
```
Model-Registry anzeigen:
```
python scripts/run_chappie_tmux.py -- --mode model-registry
```
Filter optional:
```
python scripts/run_chappie_tmux.py -- --mode model-registry --registry-limit 5
python scripts/run_chappie_tmux.py -- --mode model-registry --registry-run-id <id>
python scripts/run_chappie_tmux.py -- --mode model-registry --registry-model-id <model>
python scripts/run_chappie_tmux.py -- --mode model-registry --registry-nonzero
```
Projekt-Overview:
```
python scripts/run_chappie_tmux.py -- --mode overview
python scripts/run_chappie_tmux.py -- --mode overview --overview-limit 5 --overview-save
```

Chat Log Curation (Teaching Units):
```
python scripts/chatlog_to_units.py --input /pfad/chatlog.txt --output storage/inbox/chat_logs/chat_units.jsonl
python scripts/run_units_pipeline.py --units storage/inbox/chat_logs/chat_units.jsonl --task "Chat Log Units"
```
Bei kurzen Chats: `--quality-min-chars 10`.

## TTS / Voice Profiles
Profile anlegen und nutzen:
```
python scripts/tts_profiles.py create --name de-piper --engine piper --model /pfad/model.onnx --language de
python scripts/tts_profiles.py speak --name de-piper --text "Hallo!" --output hello.wav
```

## Konfiguration
Die zentrale Konfiguration liegt in `chappie_core/config.py` (immutable).
Wichtige Bereiche:
- `ChappieIdentity`: Selbstbeschreibung (nicht agentisch).
- `MemoryPolicy`: Speichergrenzen (STM/MTM/LTM).
- `RKCPolicy`: Regeln fuer Curation.
- `LLMConfig`: LLM Provider, Model-IDs, llama.cpp Parameter.
- `SystemConstraints`: harte Grenzen (kein Internet, keine Autonomie).
Optional kann eine Config-Datei geladen werden:
```
python scripts/run_chappie_tmux.py -- --config config.json
```
Default-Dateien:
- `storage/config.json` (LLM-Defaults)
- `storage/config.llm.provider` (Provider: none/transformers/llama_cpp)
Env-Overrides: `CHAPPIE__LLM__MODEL_PATH=/pfad/model.gguf`
Transformers-Modelle werden standardmaessig nur lokal geladen; Downloads
bleiben deaktiviert (`llm.allow_download=false`). Nutze fuer einen bewussten
Download den expliziten LLM-Download-Pfad und verweise danach auf das lokale
Modell.
Optional: `storage/settings.json` -> `pipeline_workspace_root` fuer externen Pipeline-Output.
Auto-Load von persistiertem Memory (optional):
`CHAPPIE__MEMORY_POLICY__LOAD_PERSISTED_ON_START=true`

## Speicher und Artefakte
- Memory-Layer: STM/MTM/LTM in `memory/`
- Artefakte liegen in `storage/artifacts/`
- RKC speichert Entscheidungen in `MemoryRecord.metadata["rkc"]`

## Abhaengigkeiten (optional)
- LLM: `python scripts/bootstrap_chappie.py --pip-extra llm` oder `pip install .[llm]` (inkl. bitsandbytes fuer 4bit)
- llama.cpp (optional, lokaler GGUF-Adapter): `python scripts/install_llama_cpp.py --variant cpu` und danach `pip install -e ".[llama]"`
- Speech: `pip install .[speech]`
- Workflows/YAML: `pip install PyYAML`
- Pipeline: externe Dependencies aus `data_curator` (pdfminer, bs4, docx, pptx, duckdb)
- Transkription: `ffmpeg` + `whisper`/`faster-whisper` oder `vosk`
- OCR: `ocrmypdf` + tesseract (oder optional `easyocr` mit GPU; benoetigt `pdftoppm`)
- PDF-Text (ohne OCR): `pdftotext` (poppler-utils)
- Vosk-Modelle sind sprachspezifisch (z.B. de/en getrennt).
- Tesseract benoetigt Sprachpakete (z.B. `deu`, `eng`).
- YAML-Config optional (benoetigt PyYAML).

Ollama ist fuer Chappie 1.0 keine Voraussetzung und wird im Standardpfad
nicht aufgerufen. Die historischen Ollama-Dateien bleiben im privaten
Checkout nur als Archivspur und werden aus dem Public-Release ausgeschlossen.
Sie sind kein unterstuetzter Provider und keine reproduzierbare Release-
Voraussetzung; der Standardpfad verwendet den deterministischen Builder.

## Fehlerbehebung
Diagnose:
```
python scripts/diagnostics.py
```
