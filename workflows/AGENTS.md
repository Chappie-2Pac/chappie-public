# workflows guidance

## Scope
Workflow engine and pipeline orchestration. The data pipeline lives in
workflows/data_curation_pipeline.py and is step-based and resumable.

## Key files
- data_curation_pipeline.py
- workflow_base.py, workflow_loader.py
- examples/ (YAML workflows)

## Change notes
- Preserve step order and manifest outputs for resume behavior.
- Update pipeline builder/templates if step names or flags change.
- Keep workflow outputs registered as artifacts.
