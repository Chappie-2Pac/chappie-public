# scripts/run_refine_codex_mini.sh

Kurz:
- Startet einen langen OpenAI-Refinement-Run mit Logging.

Wie benutzen:
- OPENAI_API_KEY=... scripts/run_refine_codex_mini.sh [pipeline_dir] [zus. flags]

Umgebungsvariablen:
- OPENAI_MODEL_ID (default: gpt-5-mini)
- REFINE_PRESET (quality|speed)
- REFINE_LANGS (default: en)
- MAX_NEW_TOKENS, MAX_OUTPUT_CHARS, TEMPERATURE
- REFINE_WORKERS (default: 2)
- OPENAI_REQUEST_RETRIES, OPENAI_RETRY_BACKOFF
