# chappie_core/settings_store.py

Kurz:
- Python-Modul: settings_store

Zweck:
- Core Logik und feste Regeln des Systems.

Wie benutzen:
- Wird von anderen Modulen importiert; lies die Klassen/Funktionen oben im File.

Wichtig:
- PIPELINE_DEFAULTS enthaelt Standardwerte fuer die LLM-Pipeline, inkl. transcribe_device=cuda.
- Optional: faster-whisper Tuning (batch/beam/compute_type) kann in pipeline_defaults gesetzt werden.
- Quality-Defaults nutzen standardmaessig Keywords aus dem Datensatz (quality_keywords_from_dataset=true).
- Chunk/Dedup Defaults: rust (fallback auf python); optional chunk_tokenizer_json fuer rust chunking.


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
