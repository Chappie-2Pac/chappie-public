# workflows/data_curation_pipeline.py guidance

## Scope
Defines the step-based pipeline (lite/full), resume behavior, and outputs
(manifest/status/summary). This is the core orchestration flow.

## Change notes
- Preserve step ordering and manifest schema for resume compatibility.
- Keep outputs written even on failure for debuggability.
- If step names or flags change, update pipeline builder and docs.
