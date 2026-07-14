# scripts/refine_teaching_units.py

Kurz:
- Refine teaching units with an LLM (offline).

Zweck:
- Startskripte und Kommandozeilen-Tools.

Wie benutzen:
- Starte mit: python scripts/refine_teaching_units.py --help
- Provider: llama_cpp | transformers | ollama | openai
- OpenAI: OPENAI_API_KEY setzen, optional OPENAI_BASE_URL, --openai-api responses|chat
- OpenAI: --openai-request-retries / --openai-retry-backoff fuer transient errors
- Parallel: --workers 2 (OpenAI/Ollama empfohlen), Transformer/Llama bleiben 1
- Für lokale Runs: siehe scripts/run_refine_local.sh


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
