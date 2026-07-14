# scripts/run_model_index.py

Kurz:
- Listet den `storage/run_model_index.jsonl`-Eintrag mit Run/Model-Verknüpfungen.

Zweck:
- Findet schnell, welche Dataset-Version (`dataset_version.json` + `lineage_id`) ein bestimmtes Modell oder Run verwendet hat.

Wie benutzen:
- `python scripts/run_model_index.py --latest 5` zeigt die fünf neuesten Trainingseinträge.
- Filter nach `--run-id` oder `--model-id`, wenn du einen speziellen Verlauf suchst.

Wichtig:
- Das Skript liest nur `storage/run_model_index.jsonl` und schreibt nichts; Index wird von `workflows/data_curation_pipeline.py` automatisch ergänzt.

Anhang:
- Siehe `scripts/run_model_index.py` im Repository für das Schema.
