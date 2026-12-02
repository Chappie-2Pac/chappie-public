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
  --output storage/pipelines/<run_id>/teaching_gold_200.json \
  --limit 200 --include-accepted --stratified --control-count 20
```

Die Controls sind bereits akzeptierte Vergleichsfälle, keine unabhängigen
semantischen Goldlabels. Zwei unabhängige Reviewer-Dateien werden anschließend
mit `scripts/review_teaching_packet.py` erzeugt und mit
`scripts/evaluate_review_agreement.py --packet <gold_packet.json> ...`
ausgewertet. Der Auswerter bindet beide Dateien an den exakten Packet-Hash und
blockiert bei fehlenden Reviews, fehlenden Rubrikdimensionen oder ungeklärten
Entscheidungs- bzw. Rubrikdifferenzen.
