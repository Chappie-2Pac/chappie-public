# tests guidance

## Scope
Pytest suite for core logic and workflows. Keep tests offline and small.

## Change notes
- Avoid network and GPU dependencies in tests.
- Use lightweight fixtures; do not rely on storage/ runtime artifacts.
