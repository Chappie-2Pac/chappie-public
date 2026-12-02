# Chappie Public Release 1.0

## Ziel

Der öffentliche Release soll den vollständigen Chappie-Quellstand abbilden.
Eine funktionale Teilmenge wie der frühere `chappie-public`-Snapshot ist nicht
ausreichend.

Der Release umfasst insbesondere den Runtime-Dispatcher, die vollständige
Datenpipeline, `chappie_core`, Interfaces, Memory, Reasoning, Workflows, den
integrierten `custom-llm-lab`-Kuratorteil, Rust-Helfer, Tests und die technische
Dokumentation.

## Aktueller Bestand

Die Zahlen in diesem Plan sind als benannte Snapshot-Werte zu lesen. Nach
weiteren QA-Commits werden sie im Release-Audit und im frisch erzeugten
`PUBLIC_RELEASE_MANIFEST.json` neu gezählt; ein älteres Staging darf nicht als
Nachweis für einen späteren Arbeitsbaum verwendet werden.

- Die 1.0-Härtungen sind in den lokalen QA-Commits enthalten; der Public-
  Exporter liest den Git-Tree und schreibt den exakten Quellcommit in sein
  Manifest. Die beiden bestehenden Nutzerdateien `LEARN_BOOK.md` und
  `LEARN_NOTICES.md` bleiben bewusst ausserhalb des Release-Commits.
- Der frühere Plan-Snapshot umfasste 595 getrackte Dateien und 318 Python-Dateien.
  Der aktuelle QA-Kandidat umfasst 610 getrackte Dateien und 326 Python-Dateien
  einschließlich der Review-Packet-, Trainingssicherheits- und
  Fidelity-Evidenztests.
- Vollständige Pipeline: `workflows/data_curation_pipeline.py`.
- Der frühere Public-Tag `v1.1.0` enthielt nur 198 Dateien und war deshalb kein
  vollständiger Chappie-Release.

## Einschließen

- Alle funktionalen Quellpakete und Launcher unter `chappie_core/`, `interfaces/`,
  `memory/`, `reasoning/`, `workflows/`, `scripts/`, `artifacts/` und
  `custom-llm-lab/data_curator/`.
- Rust-Quellen und Cargo-Metadaten.
- Offline-Tests, Beispielkonfigurationen, Beispiel-Inputs und reproduzierbare
  Workflow-Beispiele.
- Nutzer- und Entwicklerdokumentation, soweit sie keine privaten Arbeitsnotizen
  oder persönlichen Infrastrukturpfade enthält.

## Ausschließen oder vor Veröffentlichung bereinigen

- Modelle, Gewichte, Tokenizer, Datensätze, Datenbanken, JSONL-Läufe, Caches,
  Pipeline-Workspaces, Logs und sonstige Runtime-Artefakte.
- Credentials, private Schlüssel, lokale CA-/Integrity-Zustände und Host-
  Inventare mit nichtöffentlichen Angaben.
- Interne `AGENTS.md`-Dateien, Codex-/Handoff-/Context-Arbeitsnotizen und
  persönliche Entwicklungsprotokolle.
- Dokumentationsstellen mit persönlichen absoluten Pfaden oder internen
  Projekt-/Tool-Bezügen; diese werden entweder verallgemeinert oder nicht in den
  öffentlichen Snapshot übernommen.

Das Entfernen dieser privaten bzw. operativen Inhalte darf keine funktionalen
Chappie-Module, Pipeline-Schritte oder Tests aus dem Quellrelease entfernen.

## Release-Metadaten

- Zielversion: `1.0.0` (Git-Tag `v1.0.0`, nutzerseitig Chappie 1.0).
- Paketname und Runtime-Identität bleiben Chappie; kein Umbenennen in eine
  künstlich reduzierte `safe-core`-Edition.
- Die bestehende proprietäre Lizenzangabe bleibt erhalten und ist für den
  Release durch den Text in `LICENSE` konkretisiert; es wird keine
  Open-Source-Lizenz unterstellt.

## Abnahme vor Veröffentlichung

1. Release-Staging aus dem vollständigen Quellstand erzeugen.
2. Include-/Exclude-Inventar und Pfad-/Geheimnisscan prüfen.
3. Alle Python-Dateien kompilieren; Rust-Projekte syntaktisch prüfen.
4. Offline-Test-Suite und definierte CLI-/Pipeline-Smokes ausführen.
5. Paketmetadaten, README, Runtime-Version und Dokumentation auf `1.0.0`
   synchronisieren.
6. Prüfen, dass keine Modelle, privaten Daten, Runtime-Artefakte,
   `AGENTS.md`-Dateien oder Credentials im Staging liegen.
7. Release-Archiv und Dateiinventar gegen den lokalen Vollstand gegenprüfen.
8. Erst danach den Nutzer informieren; Push, Tag und GitHub-Release erfolgen
   erst nach ausdrücklicher Bestätigung.

Der generierte `PUBLIC_RELEASE_MANIFEST.json` enthält öffentliche SHA-256-
Datei-Hashes. Die präzise Gitleaks-Ausnahme für diese Metadatei ist in
`.gitleaks.toml` dokumentiert; alle Quell- und Laufzeitdateien bleiben unter
dem normalen Geheimnisscan.

## Abnahmeprotokoll (laufender QA-Stand)

- Historischer Test-Snapshot: Root-Suite `362 passed, 1 skipped`,
  `testsuite.py` `300 passed` und Curator-Suite `62 passed, 1 skipped`.
- Aktueller QA-Snapshot: Root-Suite `476 passed, 1 skipped`,
  `testsuite.py` `408 passed` und Curator-Suite `68 passed`.
- `.venv/`, `storage/`-Runtime und der unversionierte Curator-`venv/` werden
  nicht gelesen und nicht veröffentlicht.
- Python-3.10-Kompilierung aller getrackten Python-Dateien ist erfolgreich;
  ein globaler Lauf über lokale Drittanbieter-Venvs ist absichtlich kein
  Release-Test.
- Llama.cpp CPU-Bundle, Python-Binding, Installer-Dry-Run und Tiny-GGUF-Smoke
  sind erfolgreich; CUDA bleibt von Host-Treiber/Runtime abhängig.
- Der lokale Qwen-2.5-3B-Unsloth-Pfad wurde real mit 1 Epoche/3 Schritten auf
  der GTX 1660 Ti ausgeführt; der lokale Transformers-4-bit-Inferenzpfad
  erzeugte ebenfalls eine endliche Antwort.
- Alle fünf Beispiel-Workflows validieren; drei deterministische Workflows
  wurden Ende-zu-Ende mit `--workflow-skip-llm` ausgeführt.
- Rust `chunk`/`dedup` wurden offline gebaut, formatiert, direkt gesmokt und
  in einer frischen Full-Pipeline real verwendet.
- Ein frischer PDF-Lauf endet mit `diagnostics=4`, `recoveries=4`,
  `failures=0`; unreparierte Extraktionsfehler brechen jetzt ab.
- Ein Teil-/Resume-Lauf übersprang vorhandene Marker korrekt; fehlende
  Full-Curator-Voraussetzungen und ein leerer akzeptierter Export brechen mit
  verständlicher, fail-closed Meldung ab.
- Der zuletzt aufgezeichnete Source-only-Public-Staging-Snapshot des
  QA-Kandidaten enthielt 579 Quelldateien und schloss 33 bewusst
  interne/private Pfade aus, davon 7 historische Legacy-Ollama-Dateien. Im
  exportierten Baum liefen `pytest`
  mit `467 passed, 7 skipped`, `testsuite.py` mit `407 passed, 1 skipped` und
  die Curator-Suite mit `60 passed, 5 skipped`; Python-Kompilierung, Gitleaks,
  Wheel, Installer-Dry-Run, Rust-Tests/-Builds und ein realer CLI-Smoke sind
  ebenfalls dokumentiert. GitHub-Push/Tag/Release bleibt ausdrücklich
  benutzerfreigabepflichtig.

## Rust-Engine-Abnahme

Die Rust-Engines unter `rust_tools/` sind jetzt der Standard für Chunking und
Deduplizierung. Python bleibt ein expliziter Override und wird bei fehlenden
Rust-Voraussetzungen sichtbar als Fallback protokolliert.

Lokaler Vergleich mit den vorhandenen Release-Binaries und einem identischen
Tokenizer:

- Chunking: 1.200 Dokumente / 6,9 MB, Rust median `2,1338 s`, Python median
  `2,9441 s` — Rust etwa `1,38x` schneller; 2.400 Ausgabesätze jeweils.
- Deduplizierung: 1.200 Datensätze / 0,6 MB, Rust median `0,0421 s`, Python
  median `0,1274 s` — Rust etwa `3,0x` schneller; jeweils 302 semantisch
  identische Ausgabedatensätze.

## Nicht-Ziel

Der Release muss ohne lokale Modelle, GPU-Treiber, Systemwerkzeuge und externe
Dienste nicht vollständig startfähig sein. Diese Laufzeitvoraussetzungen werden
dokumentiert, aber nicht als Quellcode- oder Datenbestand in Git eingecheckt.
