# Chappie 1.0 Abnahme- und QA-Matrix

Dieses Dokument ist der verbindliche Arbeitsstand fuer die 1.0-Abnahme. Eine
gruenen Pytest-Lauf allein gilt nicht als Release-Freigabe.

## Release-Gate

Die 1.0 darf erst vorbereitet werden, wenn jeder Punkt entweder mit einem
reproduzierbaren Test belegt oder als externe/optionale Grenze dokumentiert ist.

### A. Reale CLI und Menues

- [x] Exakter Startpfad `python3 scripts/run_chappie_tmux.py -- --mode cli`
      in einer frischen TTY-Session.
- [ ] Jeder Startmenue-Ordner und jedes Leaf-Aktion mindestens einmal live.
- [ ] Jede erreichbare Untermenue-Option mit gueltigem Wert.
- [ ] Jede Untermenue-Ebene mit `q`, `back`, `exit`, leerer Eingabe, EOF und
      Ctrl-C, soweit der Terminalpfad das zulaesst.
- [ ] Kritische Toggles jeweils in beiden Zustaenden und mit anschliessendem
      Speichern/Abbrechen.
- [ ] Numerische Felder mit leerem, gueltigem, null/negativem, zu grossem und
      nichtnumerischem Wert.
- [x] Sprachvarianten `de` und `en` fuer alle Menues mit unterschiedlicher
      Darstellung.
- [x] TTY und Non-TTY-Verhalten fuer die getesteten Prozessstarter; der
      Non-TTY-tmux-Pfad wartet kontrolliert auf den Exit-Marker.
- [x] Keine Child-Aktion beendet bei Abbruch ungeplant die Eltern-CLI.

### B. Runtime, Installer und Backends

- [x] `bootstrap_chappie.py` in bestehender und frischer Venv.
- [x] Systemdependency-Dry-Run und bereits installierte Abhaengigkeiten.
- [x] Diagnostics ohne falsche positive/negative Backendmeldung.
- [x] Rust `chunk` und `dedup`: Build, Format, Unit-Smoke und reale Pipeline.
- [x] Deterministische Pipeline: scan bis train-stub, ein fail-closed
      Fehlerpfad und Resume mit wiederverwendeten Step-Markern sind getestet.
- [x] Lokales Qwen-2.5-3B-Training mit explizitem Real-Training (1 Epoche,
      3 Schritte, lokales Modell, GPU, Adapter- und Report-Erzeugung).
- [x] llama.cpp CLI und Python-Binding mit kleinem GGUF-Smoke; CUDA-, CPU-
      und GLIBC-Grenzen separat dokumentieren.
- [x] Transformers-Pfad mit lokalem Qwen-3B-4-bit-Inferenz-Smoke; GPU-OOM und
      fehlende lokale Modelle werden als klare Fehler behandelt. Der lokale
      Mistral-7B-Vollpräzisionspfad bleibt auf dieser 6-GB-GPU eine dokumentierte
      Speichergrenze und wurde nicht als Erfolg simuliert.

### C. Teaching Units

- [x] Gold-Dokumente mit erwarteten Kernaussagen, Zitaten und Quellenpfaden.
- [ ] Jede Quelle vollstaendig verarbeitet oder mit begruendeter Segmentliste
      als nicht verarbeitet markiert.
- [x] Jede neu erzeugte Unit hat stabile Source-ID, Datei, Abschnitt/Offset,
      Hash und Transformationsherkunft.
- [x] Zitate/Auszuege bleiben wortgetreu; Abweichungen werden markiert.
- [x] Strukturvalidator, Qualitaetsgate und Quellenfidelitaet laufen getrennt.
- [ ] Semantische Kriterien: Aussagegehalt statt blosses Thema-Zusammenfassen,
      keine erfundenen Behauptungen, ausreichende Detailtiefe, keine Duplikate.
- [x] Gold-Set-Metriken und eine manuell nachvollziehbare Stichprobe sind
      dokumentiert.
- [x] Bekannte schlechte Einheiten werden als Regressionstest abgewiesen.
- [x] Repair-Schritte sind nicht-destruktiv und erzeugen Vorher/Nachher-Reports.

### D. Dokumentation und Release

- [x] README, Benutzer-, Entwickler- und Help-Dokumentation beschreiben den
      tatsaechlichen Standardpfad.
- [x] Installer-/Backend-Voraussetzungen und optionale Grenzen sind explizit.
- [ ] Release-Metadaten, Versionsnummer, Changelog und Audit-Bundle stimmen
      nach dem finalen Commit und Public-Staging ueberein.
- [ ] Git-Status enthaelt keine unbeabsichtigten Runtime-Artefakte.
- [ ] GitHub-Release/Push erfolgt erst nach separater Benutzerfreigabe.

## Aktueller belastbarer Stand

- `HEAD` ist aktuell `9642383`; die QA-Härtungen dieses Arbeitsstands sind noch
  nicht committed und deshalb noch nicht exportierbar.
- Root-Suite: `testsuite.py` zuletzt `285 passed`; die explizite Curator-Suite
  zuletzt `62 passed, 1 skipped`. Der modellabhängige Skip ist dokumentiert.
- Ein PDF-End-to-End-Lauf meldete `diagnostics=4`, `recoveries=4`,
  `failures=0`; echte unreparierte Extraktionsfehler führen jetzt zu Exit 1.
- Das Gold-Set `quality_fixtures/example_run_intro.*` läuft mit vollständiger
  Coverage und manueller Review auf `pass`. Das ist ein belastbarer Goldstandard
  für die Fixture, aber kein Beweis, dass alle historischen Quellen semantisch
  perfekt sind; der breite Bestandsaudit hatte weiterhin Review-Einheiten.
- Ollama ist kein Standard- oder Release-Voraussetzung; der alte Pfad bleibt
  nur als explizites Experiment erhalten. Das lokale 3B-Modell und
  llama.cpp sind getrennte, geprüfte optionale Pfade.
- Der aktuelle Arbeitsbaum enthaelt die bestehenden Nutzer-Aenderungen in
  `LEARN_BOOK.md` und `LEARN_NOTICES.md`; sie gehoeren nicht in automatische
  Release-Commits.

## Entscheidungsregel

Ein Punkt mit `review`, `warn`, `optional missing`, ungepruefter Quelle oder
manuell nicht nachvollziehbarer Teaching Unit bleibt offen. Erst wenn die
Restliste leer oder mit einer klaren externen Grenze begruendet ist, darf die
Version 1.0 als releasebereit bezeichnet werden.
