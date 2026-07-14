# chappie_core/access_guard.py guidance

## Scope
Security gate for all network actions. Enforces passphrase/derived modes and
controls local vs external access. Treat as security-critical.

## Change notes
- Never allow silent network actions.
- Preserve explicit user intent requirements.
- If logic changes, update docs and consider integrity/rekey behavior.
