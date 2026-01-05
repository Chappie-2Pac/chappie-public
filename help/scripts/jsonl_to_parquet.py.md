# scripts/jsonl_to_parquet.py

Kurz:
- Konvertiert JSONL zu Parquet (optional, braucht pyarrow).

Beispiel:
```bash
python scripts/jsonl_to_parquet.py --input storage/pipelines/<run_id>/extracted_text.jsonl --output storage/pipelines/<run_id>/parquet/extracted_text.parquet
```

Hinweis:
- Bei Ordnern werden alle *.jsonl in ein Ausgabeverzeichnis konvertiert.
