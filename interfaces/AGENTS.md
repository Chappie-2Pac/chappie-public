# interfaces guidance

## Scope
CLI and UI layers: menus, status views, help text, and user-facing output.
The interface should stay thin and call orchestrators in scripts/workflows.

## Key files
- cli.py (entry for menus and commands)
- help_content.py (user help text)
- ui_layers/* (status, sidebar, live updates)

## Change notes
- Keep UI deterministic and non-autonomous.
- Update help_content.py when commands, flags, or behaviors change.
- Avoid network actions here; delegate to orchestrators.
