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

Für die vollständige 1.0-Goldstichprobe werden 200 release-ready reale
Nicht-Control-Units, 10 positive Controls und 10 negative Review-Controls
aufgenommen:

```bash
python scripts/build_teaching_review_packet.py \
  --input storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/teaching_gold_220.json \
  --limit 220 --accepted-only --stratified \
  --control-count 10 --negative-control-count 10
```

Das Packet enthält 200 deterministisch akzeptierte reale Nicht-Control-Units
plus 20 Controls. `--accepted-only` schließt bekannte Quality-/Provenienz-
Probleme aus; die 10 negativen Controls bleiben absichtlich Review-Units und
erhalten ihre unabhängigen Solllabels erst durch den Control-Gold-Autor. Für
die echte Gold-Prüfung muss dieselbe, bytegleiche
JSONL-Datei mit `--records` verwendet werden; der Packet-Builder schreibt ihre
`input_sha256`-Bindung in das Packet:

```bash
python3 scripts/review_teaching_packet.py \
  --input storage/pipelines/<run_id>/teaching_gold_220.json \
  --records storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/review_a.json \
  --reviewer reviewer-a \
  --attestation "$CHAPPIE_REVIEW_ATTESTATION_A"
python3 scripts/review_teaching_packet.py \
  --input storage/pipelines/<run_id>/teaching_gold_220.json \
  --records storage/pipelines/<run_id>/quality_filtered.jsonl \
  --output storage/pipelines/<run_id>/review_b.json \
  --reviewer reviewer-b \
  --attestation "$CHAPPIE_REVIEW_ATTESTATION_B"
python3 scripts/evaluate_review_agreement.py \
  --packet storage/pipelines/<run_id>/teaching_gold_220.json \
  --records storage/pipelines/<run_id>/quality_filtered.jsonl \
  --review-a storage/pipelines/<run_id>/review_a.json \
  --review-b storage/pipelines/<run_id>/review_b.json \
  --report storage/pipelines/<run_id>/agreement.json \
  --mode human-gate
```

Der Auswerter bindet beide Dateien an den exakten Packet- und JSONL-Hash,
verlangt `evidence_mode=full_jsonl_record`, unabhängige Session-Attestierungen
und blockiert bei fehlenden
Reviews, fehlenden Rubrikdimensionen oder ungeklärten Entscheidungs- bzw.
Rubrikdifferenzen.
