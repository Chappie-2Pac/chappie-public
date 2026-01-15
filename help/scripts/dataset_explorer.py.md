# scripts/dataset_explorer.py

Kurz:
- Zusammenfassung: Coverage, Qualität, Lineage, Eval und Training-Report pro Pipeline-Run.

Zweck:
- Hilft beim schnellen Überblick über Dataset-Qualität, Coverage-Statistiken und Training-Determinismus.
- In der CLI zeigt `--mode dataset-explorer` im Hauptscript zusätzlich eine kleine TUI (Sidebar + Status).

Wie benutzen:
- Einzelner Run:
  ```
  python scripts/run_chappie.py --mode dataset-explorer --dataset-explorer-run-id <run_id>
  ```
- Neue Runs (TTY) bekommst du eine TUI im CLI (falls keine `--dataset-explorer-json`/`--out` gesetzt).
- JSON-Ausgabe: `--dataset-explorer-json` oder `--mode dataset-explorer --dataset-explorer-json`.
- Neuesten Run: `--dataset-explorer-latest 1`, mehrere: `--dataset-explorer-latest 3`.
- Alternativ direkt in scripts: `python scripts/dataset_explorer.py --run-id <run_id> --latest 0`.

Wichtig:
- Die TUI enthält Schrittzahlen, Coverages, Counts für Teaching Units/Transcribed und den Training-Report mit Determinismus/Seed.
- Im CLI aktiviert `run_chappie` automatisch den Dataset-Explorer-Layer, die Sidebar zeigt „Dataset Explorer“ neben Hardware/Status.
- JSON-Output ist ideal für Automatisierungs-Skripte oder Reporting.

Anhang:
- Ergebnisse werden aus `storage/pipelines/<run_id>/pipeline_summary.json`, `dataset_version.json`, `quality_report.json`, `eval_report.json`, `pipeline_quality_report.json` und `training_report.json` gezogen.
