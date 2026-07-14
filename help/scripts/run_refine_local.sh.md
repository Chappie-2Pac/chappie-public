# scripts/run_refine_local.sh

Kurz:
- Startet einen lokalen Refinement-Run (transformers) mit Presets fuer Qualitaet oder Speed.

Wie benutzen:
- scripts/run_refine_local.sh [pipeline_dir] [zus. flags]

Umgebungsvariablen:
- REFINE_PRESET (quality|speed)
- REFINE_LANGS (default: en)
- LOCAL_MODEL_ID (optional, sonst nimmt er Mistral 7B oder Qwen 3B)
- REFINE_QUANT (default: 4bit)
- MAX_GPU_MEMORY_GB (default: 6)
- REFINE_WORKERS (default: 1)
- MAX_NEW_TOKENS, MAX_OUTPUT_CHARS, TEMPERATURE, THINKING_MODE
