# scripts/training_eval.py

Kurz:
- Vergleicht Training- und Eval-Reports zweier Runs.

Zweck:
- Schnell erkennen, ob sich Dataset/Training-Settings oder Eval-Statistiken zwischen Runs unterscheiden.

Wie benutzen:
- Mit Pipeline-Workspaces:
  - python scripts/training_eval.py --workspace-a storage/pipelines/<run_a> --workspace-b storage/pipelines/<run_b>
- Mit expliziten Reports:
  - python scripts/training_eval.py --report-a <path>/training_report.json --report-b <path>/training_report.json

Optional:
- --strict: Exit-Code != 0 bei Abweichungen.
- --no-strict: Kein Exit-Code bei Abweichungen.
- --out <path>: Diff-Report als JSON schreiben.
