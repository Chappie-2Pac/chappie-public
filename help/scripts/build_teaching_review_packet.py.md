# scripts/build_teaching_review_packet.py

Erstellt aus einem Quality-Gate-JSONL ein begrenztes, schreibgeschütztes
Review-Paket. Standardmaessig werden nur Units mit `quality_status: review`
aufgenommen; jede Unit bleibt `pending` und wird nicht in einen Trainings-
Export promotet.

```bash
python scripts/build_teaching_review_packet.py \
  --input storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/teaching_review_packet.json \
  --excerpt-chars 700
```

Mit `--limit` kann zuerst eine kleine, reproduzierbare Review-Seite erzeugt
werden. `validate_review_packet.py --require-resolved` bleibt die strukturelle
Sperre gegen offene Entscheidungen.

Für die technische Goldstichprobe werden zusätzlich 20 deterministische
Kontroll-Units aufgenommen:

```bash
python scripts/build_teaching_review_packet.py \
  --input storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/teaching_gold_220.json \
  --limit 220 --include-accepted --stratified --control-count 20
```

Das Packet enthält 200 reale Nicht-Control-Units plus 20 Controls. Die
stratifizierte Auswahl enthält dabei sowohl akzeptierte als auch markierte
Nicht-Control-Units. Die Controls sind bereits akzeptierte Vergleichsfälle,
keine unabhängigen
semantischen Goldlabels. Für die echte Gold-Prüfung muss dieselbe, bytegleiche
JSONL-Datei mit `--records` verwendet werden; der Packet-Builder schreibt ihre
`input_sha256`-Bindung in das Packet:

```bash
python3 scripts/review_teaching_packet.py \
  --input storage/pipelines/<run_id>/teaching_gold_220.json \
  --records storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/review_a.json \
  --reviewer reviewer-a
python3 scripts/review_teaching_packet.py \
  --input storage/pipelines/<run_id>/teaching_gold_220.json \
  --records storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/review_b.json \
  --reviewer reviewer-b
python3 scripts/evaluate_review_agreement.py \
  --packet storage/pipelines/<run_id>/teaching_gold_220.json \
  --records storage/pipelines/<run_id>/quality_filtered.jsonl \
  --review-a storage/pipelines/<run_id>/review_a.json \
  --review-b storage/pipelines/<run_id>/review_b.json \
  --report storage/pipelines/<run_id>/agreement.json \
  --mode human-gate
```

Der Auswerter bindet beide Dateien an den exakten Packet- und JSONL-Hash,
verlangt `evidence_mode=full_jsonl_record` und blockiert bei fehlenden
Reviews, fehlenden Rubrikdimensionen oder ungeklärten Entscheidungs- bzw.
Rubrikdifferenzen.
