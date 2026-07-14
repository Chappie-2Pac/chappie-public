# scripts/dataset_index.py

Kurz:
- Listet die Einträge aus `storage/dataset_versions.jsonl`.

Zweck:
- Schnell einen Überblick über `run_id`, `lineage_id`, SHA256, Größe, Records und Pfad der letzten Datasets bekommen, ohne jeden Pipeline-Workspace durchzugehen.

Wie benutzen:
- `python scripts/dataset_index.py --latest 5` zeigt die fünf neuesten Einträge.
- `--run-id <id>` oder `--lineage-id <id>` filtert den Index.

Wichtig:
- Das Skript ist read-only und schreibt nichts; es hilft bei Audits oder Reviews, wenn nur Metadaten benötigt werden.

Anhang:
- Index-Datei: `storage/dataset_versions.jsonl`.
