# chappie_core/settings_store.py guidance

## Scope
Default settings, load/save logic, and schema for storage/settings.json.
This drives profiles and many UI defaults.

## Change notes
- Keep DEFAULT_SETTINGS in sync with docs and storage/*.example.json.
- Avoid breaking existing keys; deprecate carefully.
- Keep workflow/pipeline defaults stable where possible.
