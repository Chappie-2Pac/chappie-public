# scripts guidance

## Scope
Entry points, CLIs, and utilities that drive the system. Keep flags and
behavior stable; many docs reference these commands.

## Key files
- run_chappie.py (main entrypoint)
- jetson_deploy.py
- chappie_assistant.py, assistant_builder.py
- diagnostics.py

## Change notes
- Maintain GPU-first defaults; require explicit CPU fallback.
- Update help docs when CLI flags or modes change.
