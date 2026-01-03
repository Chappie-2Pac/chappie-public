# chappie_core guidance

## Scope
Core services and policies: Access Guard, settings, pipeline builder/preflight,
recovery, and network policy. Treat changes here as security-sensitive.

## Key modules
- access_guard.py, access_guard_ca.py
- settings_store.py, config.py
- network_policy.py, module_integrity.py
- pipeline_builder.py, pipeline_preflight.py
- session_state.py, log_router.py

## Change notes
- Keep Access Guard behavior explicit and non-autonomous.
- If you change integrity-protected modules, expect a rekey on next run.
- Settings defaults live in settings_store.py; keep docs in sync.
