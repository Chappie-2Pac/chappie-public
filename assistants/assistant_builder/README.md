# Assistant Builder Spec

This folder contains a JSON task spec for running the assistant builder loop.

Key fields:
- `task`: name of the run.
- `sources`: input folders/files to curate.
- `pipeline`: maps directly to pipeline options (transcribe, teach-LLM, quality, curriculum).
- `promotion`: simple gate to mark runs as promoted based on evaluation metrics.

Run:
```
python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --print-summary
```

Schema:
`assistants/assistant_builder/assistant_spec.schema.json`

Wizard (interactive spec generator):
```
python scripts/assistant_wizard.py
```
