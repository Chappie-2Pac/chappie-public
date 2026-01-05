# chappie_core/settings_store.py

Kurz:
- Python-Modul: settings_store

Zweck:
- Core Logik und feste Regeln des Systems.

Wie benutzen:
- Wird von anderen Modulen importiert; lies die Klassen/Funktionen oben im File.

Wichtig:
- PIPELINE_DEFAULTS enthaelt Standardwerte fuer die LLM-Pipeline, inkl. transcribe_device=cuda.
- faster-whisper Default: compute_type=float32 (GPU stabil); optionales Tuning via batch/beam/compute_type.
- Quality-Defaults nutzen standardmaessig Keywords aus dem Datensatz (quality_keywords_from_dataset=true).
- Chunk/Dedup Defaults: rust (fallback auf python); chunk_tokenizer_json zeigt auf ein lokales tokenizer.json.


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
