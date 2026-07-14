# scripts/lineage_diff.py

Kurz:
- Vergleicht dataset_version.json zwischen zwei Pipeline-Runs.

Zweck:
- Schneller Diff fuer Dataset-Hash, Records, Bytes und Lineage-Referenzen.

Wie benutzen:
- Mit Workspaces:
  - python scripts/lineage_diff.py --workspace-a storage/pipelines/<run_a> --workspace-b storage/pipelines/<run_b>
- Mit Run-IDs:
  - python scripts/lineage_diff.py --run-id-a <run_a> --run-id-b <run_b>

Optional:
- --out <path>: Diff-Report als JSON schreiben.
- --strict: Exit-Code != 0 bei abweichender Hash/Diff.
