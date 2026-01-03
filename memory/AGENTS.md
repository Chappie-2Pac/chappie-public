# memory guidance

## Scope
Short-, mid-, and long-term memory layers with optional persistence.
Keep schemas stable to avoid breaking stored records.

## Key files
- memory_manager.py
- schemas.py
- stm.py, mtm.py, ltm.py
- persistence.py

## Change notes
- Preserve serialization formats and IDs.
- Avoid heavy runtime dependencies here.
