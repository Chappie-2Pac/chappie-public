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

- Arbeitsstand: `main` bei `ff31a6e`.
- 562 getrackte Dateien, davon 292 Python-, 240 Markdown- und 2 Rust-Dateien.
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
- Die bestehende Lizenzangabe `Proprietary / To be defined` darf nicht ohne
  ausdrückliche Entscheidung in eine Open-Source-Lizenz geändert werden.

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

## Abnahmeprotokoll

- Finales Produkt-Staging: `535` Quell-Dateien plus zwei Manifestdateien;
  `27` interne/private Vorlagen und Vorbereitungsdateien ausgeschlossen.
- `.venv/` wird nicht gelesen und nicht veröffentlicht; er bleibt lokale
  Testumgebung für optionale Erweiterungen und Abhängigkeiten.
- `133 passed` in der Pytest-Suite.
- `291` Python-Dateien im öffentlichen Staging per AST geprüft, ohne Parse-Fehler
  (`292` Python-Dateien sind im privaten Release-Prep-Commit getrackt).
- Paketbau erfolgreich als `chappie-core 1.0.0`.
- `gitleaks` ohne Befund; die Hashwerte im generierten Manifest sind über die
  eng begrenzte Konfiguration als öffentliche Dateidigests dokumentiert.
- Alle fünf Beispiel-Workflows mit `--workflow-validate-only` validiert, ohne
  Modellabruf nach dem Launcher-Fix.
- Rust-Syntax-/Buildprüfung bleibt umgebungsbedingt offen: im aktuellen
  System sind `cargo` und `rustc` nicht installiert. Die Rust-Quellen,
  `Cargo.toml`- und Lock-Dateien sind vollständig im Staging enthalten.
- Das vollständige Staging-Archiv liegt lokal unter `/tmp` und ist noch nicht
  veröffentlicht.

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
