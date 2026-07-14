# scripts/transcribe_media.py

Kurz:
- Transcribe audio/video files, OCR PDFs, and extract text/HTML into JSONL.

Zweck:
- Startskripte und Kommandozeilen-Tools.

Wie benutzen:
- Starte mit: python scripts/transcribe_media.py --help

Wichtig:
- Transkription und OCR; kann GPU nutzen (faster-whisper/EasyOCR).
- `--denylist-path` ueberspringt gelistete Pfade und schreibt defekte Medien hinein.
- faster-whisper Tuning: `--faster-whisper-batch-size`, `--faster-whisper-beam-size`, `--faster-whisper-compute-type`.


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
