# Teaching-Unit-Qualität und Reparatur

## Qualitätsaussage für die 1.0

Eine bestandene Strukturprüfung ist kein Beweis für semantische oder fachliche
Korrektheit. Chappie unterscheidet deshalb drei Ebenen:

1. **Struktur:** JSONL-Schema, Pflichtfelder, IDs, Chunk-Gruppen, Grenzen und
   Reparaturmarker.
2. **Nachvollziehbare Evidence:** Provenienz, Quell-Hash, eine konservative
   lexikalische Überlappung und bei deterministischen Builder-Units zusätzlich
   exakte Bulletzeilen-Fidelity sowie Quellenabdeckung. Naheliegende
   Negationswechsel und neue numerische Werte werden bei ausreichender
   Überlappung konservativ als Review-Signale markiert.
3. **Semantik:** Entailment, fachliche Richtigkeit, Vollständigkeit und
   pädagogischer Nutzen. Diese Ebene braucht einen Goldstandard und unabhängige
   menschliche Prüfung; sie wird durch die lokalen Regeln ausdrücklich nicht
   behauptet.

Der aktuelle lokale Evidence-Check misst `lexical_unique_token_support` und
`deterministic_extractive_source_coverage`. Eine schwach belegte, zu kurze oder
nicht quellgleiche Ausgabe wird zu `review` geroutet. Synonyme, Negationen,
Widersprüche und neu erfundene, aber plausibel klingende Fakten können damit
komplexe Widersprüche und neu erfundene, aber plausibel klingende Fakten können
damit weiterhin nicht zuverlässig erkannt werden; eine fachliche/humane
Semantikprüfung bleibt erforderlich.

## Realistischer Goldstandard- und Metrikplan

Für eine belastbare 1.0-Freigabe wird ein versionierter, kleiner Goldstandard
außerhalb der Laufzeitdaten benötigt. Der operative Review-Pfad ist inzwischen
konkret definiert:

- 200 reale Nicht-Control-Einheiten plus 20 Controls (220 Packet-Items),
  stratifiziert nach strukturiertem Schema und
  `instruction/input/output`, Unit-Typ, Quelle/Sprache, Länge, Reparaturstatus
  und Review-Status.
- 20 deterministische Kontrollfälle aus bereits akzeptierten Units. Diese
  Kontrollen prüfen die Reproduzierbarkeit der Reviewer, sind aber **keine
  unabhängigen semantischen Goldlabels**. Zusätzlich werden schwierige Fälle
  gesucht, etwa Halluzination mit einem gemeinsamen
  Schlüsselwort, Negationswechsel, fehlende Quelle, Kurs-Boilerplate,
  Übersetzung/Sprachwechsel und Near-Duplicate.
- Zwei unabhängige fachkundige Bewertungen pro Einheit, bei Uneinigkeit und bei
  jeder Rubrikdifferenz eine dritte Adjudication. Die automatische Bewertung,
  Qualitätsflags und die Control-Rolle werden im Reviewer-Frontend nicht
  angezeigt. Reviewer-Dateien tragen außerdem ihre Identität und den SHA-256-
  Hash des exakt bewerteten Packets.
- Die Übergabe der aktuellen 220er-Stichprobe wird durch
  `scripts/build_review_handoff_manifest.py` und
  `scripts/validate_review_handoff.py` an Packet-, JSONL-, Preflight- und
  Validierungshashes gebunden. Die Manifest-Datei ist nur eine
  Nachvollziehbarkeitsspur; fehlende menschliche Reviews bleiben `pending` und
  `promotion: blocked`.

Der derzeit implementierte Rubrikvertrag ist bewusst binär und fail-closed:

- `source_faithfulness`, `specificity`, `completeness`, `no_invented_claims`
  und `duplicate_free`, jeweils `pass` oder `fail`.
- Die Entscheidung lautet `accept` oder `reject`. `accept` ist nur mit fünfmal
  `pass` gültig; eine offene oder fehlende Dimension bleibt gesperrt.
- Der Reviewer-Auswerter verlangt mindestens 220 gemeinsame Packet-Items,
  davon 200 Nicht-Control-Units und 20 Controls, getrennte Reviewer-
  Identitäten, identische Packet-ID-Mengen, den passenden Packet-Hash,
  vollständige Dimensionen und Cohen-Kappa mindestens 0,80 für Entscheidung
  und Rubriken. Entscheidungs- und Rubrikdifferenzen müssen separat
  adjudiziert werden.

Die früheren 0/1/2-Felder (`source_entailment`, `factual_correctness`,
`clarity`, `pedagogical_usefulness`) bleiben ein möglicher fachlicher Ausbau,
sind aber nicht der aktuelle Release-Gate-Vertrag und dürfen nicht als bereits
gemessene 1.0-Metrik ausgegeben werden.

Die Release-Metriken werden auf einem Kalibrierungsteil und einem unangetasteten
Prüfteil getrennt ausgewiesen:

- **False-accept-Rate:** Anteil goldener kritischer Fehler in `accepted`.
- **Critical-error recall:** Anteil kritischer Fehler, die mindestens `review`
  erreichen.
- **Gold-Precision von accepted:** Anteil fachlich tragfähiger Einheiten in
  `accepted`.
- **Review-Rate und Coverage:** Wie viele Einheiten werden geprüft bzw. wie
  viel Material bleibt nach dem Gate nutzbar.
- **Interrater-Übereinstimmung:** beobachtete Übereinstimmung und Cohen-Kappa
  je Entscheidung und Rubrik; der aktuelle technische Gate-Wert ist mindestens
  0,80 bei mindestens 220 gemeinsamen Packet-Items (200 davon Nicht-Control-
  Units). Ein bestandenes Agreement-Gate beweist keine fachliche Wahrheit.
- **Idempotenz und Textverlust:** zwei identische Durchläufe, Hash-/Segment-
  Vergleich und 0 unbegründete Textverluste.

Als 1.0-Gate gelten als realistische Mindestwerte `False-accept-Rate <= 2 %`,
`Critical-error recall >= 95 %`, `Gold-Precision >= 98 %` auf dem Prüfteil und
eine dokumentierte menschliche Abnahme der verbleibenden Reviews. Das sind
Releasekriterien für einen begrenzten Datensatz, kein Beweis absolut perfekter
Qualität.

Diese Schwellenwerte sind vorgeschlagene 1.0-Gate-Kriterien, keine bereits
erreichten Messwerte. Sie dürfen erst als erfüllt gelten, wenn der versionierte
Goldstandard, zwei unabhängige Bewertungen und die Auswertung tatsächlich
vorliegen.

Für reproduzierbare, quellenbezogene Regressionen ist im Projekt zusätzlich
`scripts/evaluate_teaching_units.py` mit dem Beispiel
`quality_fixtures/teaching_gold.example.json` vorhanden. Dieser Evaluator prüft
explizite Aussagen, kurze Zitat-Ausschnitte, Quellenabdeckung, Duplikate und
Provenienz; eine offene semantische Bewertung bleibt absichtlich ein manueller
Schritt.

## Befund am vorhandenen Bestand

Die folgenden Zahlen stammen aus unterschiedlichen lokalen Snapshots und sind
nicht zu einer gemeinsamen Qualitätsquote zusammenzurechnen. Der historische
Curator-DB-Export umfasst 2.027 Kandidaten; der breite deterministische
Builder-Lauf erzeugte 5.085 Units aus 2.627 Quellen.

Die lokalen Artefakte zeigen, warum diese Trennung notwendig ist:

- `teaching_units.jsonl` enthält 1.959 strukturierte Einheiten. Der Validator
  erkennt dieses Schema jetzt separat. Mit
  `--source-root custom-llm-lab/data_curator/extracted_outputs` wurden in einem
  lokalen Lauf 887 schwach quellenbelegte Ausgaben, 71 geringe Gesamtüberlappungen
  und 55 vollständig unbelegte Ausgaben zur Prüfung markiert. Das sind
  lexikalische Warnungen, keine semantischen Fehlerbeweise.
- `training_ready_units.jsonl` enthält 2.027 Einheiten: 1.959 kuratierte und
  68 rohe Text-Chunks.
- Ein temporärer Exportlauf gegen die vorhandene DuckDB wählte 2.027 Kandidaten.
  Nach dem fail-closed Review-Gate waren 66 `accepted`, 1.959 `review` und 2
  `rejected`. Die Review-Fälle enthielten unter anderem 1.845 fehlende
  Entscheidungen, 112 niedrige Engineering-Werte, 72 erkannte Sprachwechsel,
  6 Quellüberlappungsfälle und 4 eindeutige Kurs-Boilerplate-Fälle.
- Der vorhandene 100er-Audit meldet 50/50 `layout_heavy` bei den Text-Chunks,
  47/50 `raw_open_ending` und vier `low_context`-Fälle. Das sind wertvolle
  Review-Signale, aber keine semantische Bewertung.
- `final_train.repair-report.json` dokumentiert 3.117 verlustfreie
  Segmentierungen und drei Endmarker zur Prüfung. Auch das belegt nur
  Form-/Reparaturtreue, nicht fachliche Richtigkeit.
- Die nachvollziehbare Fidelity-Stichprobe des breiten Builder-Snapshots ist
  als `quality_fixtures/broad_v6_manual_review.example.json` abgelegt. Sie
  umfasst 12 explizite Einzelentscheidungen (4 accept, 8 reject, 0 pending),
  ist aber ausdrücklich keine Zwei-Reviewer-/220-Item-Goldstandard-Abnahme
  mit 200 realen Nicht-Control-Units plus Controls.
- Die zugehörige Quellenbilanz ist als
  `quality_fixtures/broad_v6_source_coverage.example.json` versioniert. Sie
  weist 2.598 vertretene Inhaltsquellen und 29 explizit klassifizierte
  Nicht-Lehrinhalt-Stubs aus; die deterministische Inhaltsabdeckung beträgt
  1.0. Das ist eine Abdeckungsbilanz, kein semantischer Qualitätsnachweis.

Diese Zahlen dürfen nicht als Qualitätsquote des finalen Modells interpretiert
werden. Besonders die 1.845 fehlenden Entscheidungen zeigen, dass der Bestand
vor einer Trainingspromotion noch menschlich oder durch eine nachvollziehbare
Kurationsrunde bewertet werden muss.

## Grundsatz

Teaching Units werden zuerst repariert und geprüft. Ein Datensatz wird nicht allein wegen
einer Längenüberschreitung verworfen. Harte Zeichenlimits werden durch lesbare Segmentierung
mit Herkunftsmetadaten ersetzt.

## Generator

`scripts/build_teaching_units.py` verwendet standardmaessig 4.000 Zeichen pro
Quellenfenster und 6.000 Zeichen Ausgabebudget sowie bevorzugt Absatz-, Satz-
und Wortgrenzen. Bei begrenzten Ausgaben bleiben die Datensätze erhalten; sie
enthalten dann:

- `output_truncated: true`
- `output_truncation_reason: max_output_chars`
- `input_boundary_safe: true`
- `output_boundary_safe: true`

Diese Markierungen sind für spätere menschliche oder lokale kuratorische Prüfung gedacht.

Nach einem bestandenen Agreement-Gate kann
`scripts/promote_reviewed_units.py` die geprüften Einheiten in eine separate
Trainingsdatei übernehmen. Das Gate bindet Packet und vollständige JSONL per
SHA-256, verlangt eine separat erstellte und ebenfalls gebundene
`control_gold.json`, zwei unabhängige menschliche Reviewer sowie bei Differenzen
eine Adjudication, akzeptiert nur `quality_status=accepted` ohne deterministische
Quality-/Provenienzflags und schreibt atomar. Die Untergrenze beträgt fest 220
Packet-Items (200 Nicht-Control-Units plus 20 Controls) und Kappa 0,80. Bei
einem Fehler bleibt die Promotion gesperrt und eine bestehende Ausgabe
unverändert.

Der separate Quality-Gate-Aufruf kann die deterministische Quellenabdeckung
zusätzlich erzwingen:

```bash
python3 scripts/quality_gate.py \
  --input teaching_units.jsonl \
  --output teaching_units.quality.jsonl \
  --report teaching_units.quality.json \
  --min-source-coverage 0.75
```

`teaching_unit_extractive_evidence` ist ein nachvollziehbarer Nachweis gegen
erfundene oder stark verkürzte Extractive-Ausgaben, aber kein Beweis fachlicher
Richtigkeit.

Für die verbleibenden Fälle erzeugt `scripts/build_teaching_review_packet.py`
ein begrenztes JSON-Paket mit Quellen-/Evidenz-Ausschnitten und fünf offenen
Rubrikdimensionen. Strukturierte `core_idea`-/`key_points`-Units werden dabei
ebenfalls lesbar dargestellt; Kürzungen werden markiert. `validate_review_packet.py
--require-resolved` blockiert solange eine Entscheidung `pending` ist. Der
Review-Auswerter blockiert zusätzlich fehlende unabhängige Reviewer, einen
fremden Packet-Hash und ungeklärte Rubrikdifferenzen.

Eine lokale, nicht-promotende Modellvorprüfung kann mit
scripts/llm_review_teaching_packet.py erfolgen. Mit --records werden gekürzte
Packetfelder durch vollständige JSONL-Quell-/Ausgabefelder ersetzt. Die Ausgabe
trägt automated_llm sowie Modell-, Prompt- und Packet-Hash-Metadaten, wird nach
jeder Unit atomar gespeichert und lässt Unsicherheit oder fehlende Evidenz
pending. Diese Spur ist ein diagnostischer Hinweis und kein Ersatz für zwei
unabhängige menschliche Bewertungen.

Der LLM-Extractor akzeptiert eine Einheit nur, wenn `type`, `topic`, `core_idea`,
`why_it_matters` und mindestens ein `key_points`-Eintrag nichtleer vorhanden
sind. Das ist ein Mindestvertrag gegen leere Modellobjekte, keine fachliche
Semantikprüfung.

## Prüfung

```bash
python3 scripts/validate_teaching_units.py \
  --input teaching_units.jsonl \
  --report teaching_units.validation.json
```

Der Validator verändert die Eingabedatei nicht. `status: review` bedeutet, dass mindestens
ein Datensatz geprüft werden muss; es bedeutet nicht automatisch, dass der Datensatz Müll ist.

Für Einheiten mit `instruction/input/output` kann der Evidence-Schwellenwert
explizit gesetzt werden:

```bash
python3 scripts/validate_teaching_units.py \
  --input teaching_units.jsonl \
  --report teaching_units.validation.json \
  --min-output-support 0.5
```

`review_output_grounding` bedeutet dabei nur „zu wenig gemeinsame Inhaltstoken
mit der verfügbaren Quelle“ und nicht „semantisch falsch“. Der Report enthält
deshalb `semantic_validation.performed: false`.

## Custom-LLM-Reparatur

Für bereits exportierte Einheiten ist die Reparatur absichtlich separat und nicht-destruktiv:

```bash
python3 custom-llm-lab/data_curator/repair_training_units.py \
  --input custom-llm-lab/data_curator/final_train.jsonl \
  --output /tmp/final_train.repaired.jsonl \
  --report /tmp/final_train.repair-report.json
```

Die Originaldatei bleibt unverändert. Lange Texte werden segmentiert, Marker wie `...` oder
`[truncated]` werden zur Prüfung gemeldet und nicht automatisch entfernt.
## Trainingsvertrag

Der finale Mistral-Export verwendet `training_mode: self_supervised_continuation`
und ein bewusst leeres `output`. Die lokalen Trainer in
`scripts/train_transformers.py` und `scripts/train_unsloth.py` ignorieren dieses
Metadatenfeld beim Laden, formatieren aber `instruction` und `input` als
kausalen Text und verwerfen keine gültigen Datensätze. Das ist kein
response-only-SFT: Der Loss liegt auf dem formatierten Text.

Vor einer späteren Trainingsfreigabe kann dieser Vertrag offline geprüft werden:

```sh
python3 scripts/validate_training_contract.py \
  --input work/quality_master_20261101_final/12_mistral_accepted.jsonl \
  --report work/quality_master_20261101_final/16_training_contract.json
```

Die Prüfung lädt weder Modelle noch Tokenizer und führt kein Training aus.

## Export-Sicherheitsregel

`custom-llm-lab/data_curator/export_training_ready_units.py` akzeptiert
unkuratierte oder ausdrücklich verworfene Einheiten nicht mehr stillschweigend.
Historische Review-Zeilen werden auf die neueste Entscheidung reduziert;
Einheiten ohne `keep`-/`revise`-Entscheidung landen in `review`, `drop` landet in
`rejected`, und exakte Textduplikate werden fail-closed nach `review` verschoben.
Erkennbare Kurs-Intro-/Outro-Texte werden ebenfalls nur markiert. Vor jedem
Trainer filtert der Trainingsvertrag zusätzlich `quality_status != accepted`,
Review-Provenienz und Reject-Entscheidungen. Das Gate verhindert damit eine
stille Promotion, ersetzt aber weder den Goldstandard noch die menschliche
Abnahme.
