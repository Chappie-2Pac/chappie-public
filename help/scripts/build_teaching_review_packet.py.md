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
