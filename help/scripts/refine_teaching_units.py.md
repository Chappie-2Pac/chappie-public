# scripts/refine_teaching_units.py

Kurz:
- Refine teaching units with a local LLM or an explicitly network-gated provider.

Zweck:
- Startskripte und Kommandozeilen-Tools.

Wie benutzen:
- Starte mit: python scripts/refine_teaching_units.py --help
- Provider: llama_cpp | transformers | openai. Ollama is retained only as a
  legacy, explicitly requested experiment and is not part of the 1.0 support
  or acceptance path.
- OpenAI: OPENAI_API_KEY setzen, optional OPENAI_BASE_URL, --openai-api responses|chat
- OpenAI: --openai-request-retries / --openai-retry-backoff fuer transient errors
- Parallel: --workers 2 (OpenAI empfohlen), Transformer/Llama bleiben 1
- Für lokale Runs: siehe scripts/run_refine_local.sh


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
