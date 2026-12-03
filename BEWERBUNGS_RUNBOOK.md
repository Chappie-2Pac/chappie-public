# Chappie – Bewerbungs- und Demo-Runbook

Dieses Dokument beschreibt den reproduzierbaren lokalen Vorführpfad für den
kuratierten Chappie-1.0-Betriebsmodus. Der Betreiber stellt den Quellenordner
vorab zusammen und darf danach `auto allow` verwenden. Für einen Full-Run mit
Training wird zusätzlich die ausdrückliche Option
`--pipeline-operator-curated` benötigt; sie ersetzt nur die fehlende
Einzelentscheidung durch die Betreiberfreigabe des Quellenordners und nicht
die deterministischen Sicherheitsgates. Das ist keine Garantie, dass beliebige
rohe Massendaten automatisch relevant oder semantisch perfekt sind. Die
Prüfung von 220 Packet-Items (200 reale Units plus 20 Controls) durch zwei
Reviewer bleibt für die vollständige 1.0-Abnahme als offenes Pflicht-Gate
sichtbar. Der operator-kuratierte Betriebsmodus darf sie
als ausdrücklich externe Grenze behandeln, aber nicht als vollständige
semantische Zertifizierung ausgeben.

## 1. In fünf Minuten startklar

Im Repository-Verzeichnis:

```bash
python3 scripts/bootstrap_chappie.py --pip-extra llm
source .venv/bin/activate
python3 scripts/diagnostics.py --json
```

Der Bootstrap installiert (über den Systempaketmanager) `cargo`/`rustc`,
holt die gelockten Rust-Abhängigkeiten und baut beide Standard-Engines. Für
eine bewusst schlanke, bereits vorbereitete Umgebung kann der Rust-Schritt
mit `--skip-rust` übersprungen werden; dann muss Python explizit als Engine
gewählt werden. Die Rust-Chunk-Grenzen funktionieren ohne Modell-Tokenizer
deterministisch über Wortfenster; für modellgenaue Grenzen kann ein lokales
`tokenizer.json` angegeben werden.
`CARGO_TARGET_DIR` kann dabei ein gemeinsames absolutes Zielverzeichnis
vorgeben; Pipeline und Diagnostics finden die dort erzeugten Release-Binaries
ebenfalls. Diagnostics meldet fehlende Standard-Engines mit Exit 1.
Bootstrap verwendet standardmäßig `--no-cache-dir` und prüft vor der
Installation den freien Platz für die gewählten Extras (10 GiB für `llm`,
12 GiB für `training`, 2 GiB für `llama`). Bei zu wenig Speicher wird vor dem
Anlegen der Venv abgebrochen; `--allow-low-disk` ist nur für bewusst begrenzte
Testläufe vorgesehen.

Zur Kontrolle:

```bash
cargo --version
rustc --version
```

Die Engines liegen als Quellcode unter `rust_tools/`; Runtime-Daten, Modelle,
Caches und die lokale virtuelle Umgebung gehören nicht in den Public-Export.

## 2. Der sichtbare Chappie-Start

Der einzige Benutzer-Startpfad ist:

```bash
python3 scripts/run_chappie_tmux.py -- --mode cli
```

Im CLI `start` eingeben. Für eine kurze Vorführung eignen sich:

- Startmenü und `help`/`settings` zeigen;
- `q` zum kontrollierten Beenden;
- die Status-Seite im zweiten tmux-Fenster beobachten.

Der Dispatcher `scripts/run_chappie.py` ist ein interner Prozess des
Launchers, kein zweiter Produktstart.

## 3. Reproduzierbarer Offline-Pipeline-Smoke

Dieser Lauf verwendet nur die kleine, öffentliche Markdown-Beispieldatei,
keine Suche und keinen externen Dienst. Für reale Läufe wird der
Quellenordner vorher vom Betreiber zusammengestellt; danach kann die
Pipeline mit `auto allow` arbeiten. Die Run-ID wird automatisch erzeugt;
das Ergebnis steht danach unter `storage/pipelines/<run_id>/`.

```bash
python3 scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Bewerbungsdemo" \
  --pipeline-source example_input/example_notes.md \
  --pipeline-auto-verify \
  --pipeline-stop-after teach \
  --pipeline-no-curriculum \
  --pipeline-no-rkc \
  --pipeline-no-progressive \
  --no-run-settings
```

Wichtige Artefakte:

- `pipeline_summary.json`: Endstatus und Fehlerdetails;
- `pipeline_manifest.json`: Schritte, Outputs und Resume-Informationen;
- `pipeline_events.jsonl`: zeitliche Schrittspur;
- `teaching_units.jsonl`: erzeugte Units mit Quellenprovenienz;
- `pipeline_quality_report.json`: Coverage und Schrittqualität.

Der Smoke endet absichtlich nach `teach` und muss mit Exit-Code `0` enden.
Der vollständige Export-/Trainingspfad wird separat fail-closed geprüft:

```bash
python3 scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Bewerbungsdemo Full Gate" \
  --pipeline-source example_input/example_notes.md \
  --pipeline-auto-verify --pipeline-train-engine stub \
  --pipeline-operator-curated \
  --pipeline-no-curriculum --pipeline-no-rkc --pipeline-no-progressive \
  --no-run-settings
```

Bei einem kuratierten Quellenordner und der ausdrücklichen Option
`--pipeline-operator-curated` darf dieser zweite Lauf die technischen Gates
bis zum Export/Training durchlaufen. Einzelne Units mit Quality-, Provenienz-,
Encoding-, Kursmeta- oder Duplikatfehlern bleiben fail-closed in `review`;
`auto allow` ersetzt keine semantische Prüfung und ist keine Freigabe
beliebiger Rohdaten. Ohne die Operator-Option bleibt ein Full-Export ohne
explizite Unit-Entscheidung korrekt blockiert.

PDF-, Audio- und Videoquellen aktivieren zusätzliche Transkriptions-/OCR-
Schritte und können je nach Modell und GPU deutlich länger dauern. Für einen
kurzen Bewerbungstermin sollte deshalb der Markdown-Smoke verwendet werden.
Der frühere Belastungstest mit ungefähr 500 GB Rohdaten und rund zwei Tagen
Laufzeit zeigt die Skalierungsrichtung für vorbereitete Quellenbestände, ist
aber kein Versprechen für unkuratierte Massendaten.

## 4. Was technisch gezeigt werden kann

Chappie ist eine GPU-first, nicht-autonome Orchestrierung für Scan,
Provenienz, Chunking, Deduplizierung, Teaching Units, Quality Gates und
Training. Chunking und Deduplizierung verwenden standardmäßig die Rust-Engines;
Python ist nur ein explizit protokollierter Fallback.

Unterstützte optionale LLM-Pfade sind lokale `llama.cpp`- und
Transformers-Backends sowie ein expliziter OpenAI/API-Pfad. Ollama ist kein
Bestandteil der unterstützten oder ausgelieferten Chappie-Produktpfade; alte
Ollama-Dateien bleiben ausschließlich private Archivspuren.

Der deterministische LLM-Interface-Modus benötigt kein Modell:

```bash
python3 scripts/run_chappie_tmux.py -- --mode llm-interface \
  --llm-prompt "Status?"
```

## 5. QA-Nachweis vor einem Gespräch

Die wichtigsten lokalen Prüfungen sind:

```bash
python3 -m pytest -q
python3 testsuite.py
python3 -m pytest -q custom-llm-lab/data_curator/tests
python3 scripts/prepare_public_release.py --source-ref HEAD \
  --version 0.9.0-rc1 --dry-run
```

Der Public-Exporter liest ausschließlich den Git-Tree und erzeugt ein
SHA-256-Manifest. GitHub-Push, Tag und Release sind davon getrennte Schritte
und benötigen eine ausdrückliche Freigabe.

Die finale Version `1.0.0` wird vom Exporter fail-closed verweigert, solange
die bestandene Handoff-Validierung und der erfolgreiche Promotion-Report nicht
explizit übergeben werden:

```bash
python3 scripts/prepare_public_release.py --source-ref <reviewed-commit> \
  --version 1.0.0 \
  --handoff-validation <review_handoff.validation.json> \
  --promotion-report <promotion.json> \
  --output <public-release-1.0.0>
```

Die Goldstandard-Dateien werden zusätzlich als eine hashgebundene Übergabe
validiert. Der Builder schreibt keine Reviews und hält den Human-Gate-Status
offen:

```bash
python3 scripts/build_review_handoff_manifest.py \
  --packet <gold_packet.json> --records <quality_filtered.jsonl> \
  --preflight <gold_packet.preflight.json> \
  --validation <gold_packet.validation.json> \
  --review-a <review_a.json> --review-b <review_b.json> \
  --adjudication <adjudication.json> --agreement <agreement.json> \
  --control-gold <control_gold.json> \
  --source-commit <reviewed-commit> \
  --output <review_handoff_manifest.json>
python3 scripts/validate_review_handoff.py \
  --manifest <review_handoff_manifest.json> \
  --report <review_handoff.validation.json>
```

`promotion` bleibt bis zu zwei unabhängigen menschlichen Reviews, einer
separat erstellten Control-Gold-Datei für alle 20 Controls, einem notwendigen
Tiebreaker und einem erfolgreichen Agreement-Report blockiert. Die
Control-Gold-Datei wird nicht aus automatischen Qualitätsflags erzeugt.
Der finale Export liest das Manifest aus der Handoff-Validierung erneut ein,
validiert alle gebundenen Dateien und rechnet die Promotion gegen die echten
Review-Dateien in einem temporären Verzeichnis neu. Der im Manifest gebundene
Source-Commit muss exakt dem exportierten Commit entsprechen.

Für die vollständige 1.0-Abnahme werden zwei unabhängige
Review-Dateien mit identischen Unit-IDs benötigt. Jede Datei muss das Schema
`teaching-unit-review-v1`, eine eigene Reviewer-ID sowie die Hash-Bindung an
das exakt bewertete Packet und bei der echten Gold-Abnahme an die vollständige
`quality_filtered.jsonl` tragen; der interaktive Pfad setzt
`reviewer_kind=human_independent`. Pro Unit stehen `decision`
(`accept`/`reject`) und alle fünf Rubrikdimensionen. Der Auswerter bleibt
standardmäßig bei weniger als 220 gemeinsamen Packet-Items, weniger als 200
Nicht-Control-Units oder weniger als 20 Controls,
fehlenden Dimensionen, falschem Packet-Hash, Cohen-Kappa unter 0,8 oder
ungeklärten Entscheidungs- bzw. Rubrikdifferenzen blockiert:

```bash
python3 scripts/build_teaching_review_packet.py \
  --input <quality_filtered.jsonl> --output <gold_packet.json> \
  --limit 220 --accepted-only --stratified \
  --control-count 10 --negative-control-count 10

python3 scripts/preflight_teaching_review_packet.py \
  --input <gold_packet.json> --records <quality_filtered.jsonl> \
  --report <gold_packet.preflight.json>

python3 scripts/review_teaching_packet.py \
  --input <gold_packet.json> --records <quality_filtered.jsonl> \
  --output <review_a.json> --reviewer reviewer-a \
  --attestation "$CHAPPIE_REVIEW_ATTESTATION_A"
python3 scripts/review_teaching_packet.py \
  --input <gold_packet.json> --records <quality_filtered.jsonl> \
  --output <review_b.json> --reviewer reviewer-b \
  --attestation "$CHAPPIE_REVIEW_ATTESTATION_B"

python3 scripts/evaluate_review_agreement.py \
  --packet <gold_packet.json> \
  --records <quality_filtered.jsonl> \
  --review-a <review_a.json> --review-b <review_b.json> \
  --control-gold <control_gold.json> \
  --report <agreement.json> --mode human-gate
```

Bleiben Entscheidungs- oder Rubrikdifferenzen bestehen, bewertet ein dritter
unabhängiger Reviewer die betroffenen Units mit derselben Volltextdatei. Die
Adjudication-Datei kann mit demselben interaktiven Pfad erzeugt werden:

```bash
python3 scripts/review_teaching_packet.py \
  --input <gold_packet.json> --records <quality_filtered.jsonl> \
  --output <adjudication.json> --reviewer adjudicator-c \
  --attestation "$CHAPPIE_REVIEW_ATTESTATION_C"
```

Anschließend wird sie zusätzlich über `--adjudication <adjudication.json>` an
den Auswerter übergeben. Die Datei
`<quality_filtered.jsonl>` muss dabei bytegleich die JSONL-Datei sein, aus der das
Packet gebaut wurde; Packet und JSONL sollten gemeinsam archiviert werden.

Der Packet-Befehl erzeugt nur eine nachvollziehbare Stichprobe: alle 220
Entscheidungen bleiben zunächst `pending`; davon sind 200 release-ready reale
Nicht-Control-Units, 10 positive Controls und 10 negative Review-Controls.
Die Control-Labels sind keine automatische Ableitung, sondern werden separat
und unabhängig festgelegt. Erst zwei echte,
unabhängige Review-Mappings und gegebenenfalls ein separat gebundener Tiebreaker
können dieses Human-Gate lösen. Für den scoped operator-kuratierten Modus darf
der Nachweis als externe Grenze offenbleiben; für die vollständige 1.0 und jede
Behauptung semantischer Perfektion bleibt er erforderlich.

Die Vorprüfung liefert dafür nur eine nicht-promotende Triage: lexikalische
Quellenstützung, Quellen-/Ausgabedeckung, Kürzungen, Provenienzform,
Quality-Flags und Duplikatrisiken. Ihr Report bleibt immer
`promotion: blocked` und ersetzt keine menschliche Semantikprüfung.

Für eine lokale Modellvorprüfung kann zusätzlich dieser unterbrechbare,
hash-gebundene Lauf verwendet werden:

    python3 scripts/llm_review_teaching_packet.py \
      --input <gold_packet.json> \
      --output <automated_review_a.json> \
      --reviewer automated-qwen-a \
      --profile faithful \
      --records <quality_filtered.jsonl>

Für eine zweite technische Gegenprobe kann derselbe Befehl mit einer anderen
Reviewer-ID und dem Profil skeptical laufen. Unsichere, gekürzte oder
nicht parsebare Fälle bleiben pending. Beide Modellspuren sind als
automated_llm markiert und bleiben promotion: blocked; auch perfekte
Übereinstimmung ersetzt keine menschliche Semantikprüfung.

## 6. Ehrliche Gesprächsformulierung

> Chappie ist eine technisch geprüfte lokale 1.0 für nachvollziehbare
> LLM-Datenpipelines mit einem vom Betreiber vorsortierten Quellenordner. Die
> Runtime, Rust-Engines, Installer und fail-closed Trainingspfade sind getestet;
> nach der eigenen Quellenauswahl kann `auto allow` verwendet werden; für den
> Full-Training-Export gibt es zusätzlich die ausdrückliche Option
> `--pipeline-operator-curated`. Chappie
> behauptet nicht, beliebige Rohdaten automatisch semantisch perfekt zu
> klassifizieren. Die unabhängige 220-Item-/200-Real-Unit-/Zwei-Reviewer-
> Zertifizierung ist
> für die vollständige 1.0-Abnahme noch offen.

Damit wird die Stärke des Projekts gezeigt, ohne die offenen Grenzen als gelöst
auszugeben oder eine universelle Rohdatenqualität zu versprechen.
