# custom-llm-lab guidance

## Scope
External data curator used by the full pipeline mode. Treat as a subproject
with its own dependencies and outputs.

## Notes
- Generated datasets, caches, and model outputs are ignored by Git.
- Full mode relies on scripts inside data_curator/.
- Keep integration points stable for workflows/data_curation_pipeline.py.
