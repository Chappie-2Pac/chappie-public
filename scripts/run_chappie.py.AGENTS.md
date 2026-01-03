# scripts/run_chappie.py guidance

## Scope
Main entrypoint for all modes. This file wires settings, profiles, diagnostics,
security gates, and dispatch to CLI/workflows/pipeline/LLM interfaces.

## Change notes
- Keep flags stable; many docs reference them.
- Preserve GPU-first behavior and explicit --allow-cpu semantics.
- If you add a mode or flag, update interfaces/help_content.py and docs.
