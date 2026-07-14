# workflows/data_curation_pipeline.py

Kurz:
- Python-Modul: data_curation_pipeline

Zweck:
- Workflows und Pipeline-Ablauf.

Wie benutzen:
- Wird von anderen Modulen importiert; lies die Klassen/Funktionen oben im File.

Wichtig:
- Zentraler Pipeline-Orchestrator (scan -> classify -> build -> teach -> train).
- Lite-Mode ueberspringt externe Curator-Skripte.
- Schreibt pipeline_events.jsonl (Step-Start/Ende fuer Debugging).
- Fehler landen in pipeline_manifest.json als error + error_detail + error_id.
- Manifest-Stats enthalten recovery_overrides und benchmark_overrides (falls aktiv).


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
