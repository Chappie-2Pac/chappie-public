# scripts/pipeline_cleanup.py

Kurz:
- Raeumt abgeschlossene Pipeline-Runs sicher auf (nur completed).

Beispiel (Dry-Run):
```bash
python scripts/pipeline_cleanup.py
```

Loeschen bestaetigen:
```bash
python scripts/pipeline_cleanup.py --confirm
```

Optionen (Auszug):
- `--keep-last N` behaelt die neuesten N Runs.
- `--min-age-hours H` loescht nur Runs aelter als H Stunden.
- `--max-delete N` begrenzt die Loeschungen.
- `--verbose` zeigt Skip-Gruende.
