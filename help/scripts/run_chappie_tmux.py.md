# scripts/run_chappie_tmux.py

Kurz:
- Startet Chappie in tmux mit Sidecar oder 3-Pane-Layout.

Zweck:
- Komfortables CLI mit Status-Panel und optionalem LLM-Front-Reiter.

Wie benutzen:
- Standard (Sidebar rechts):
  - python scripts/run_chappie_tmux.py -- --mode cli
- Drei Bereiche (Status oben, CLI links, LLM rechts):
  - python scripts/run_chappie_tmux.py --layout tri -- --mode cli

Wichtig:
- --layout tri nutzt oben eine kompakte Status-Leiste (sidebar_viewer).
- --status-height steuert die Hoehe der Status-Leiste (Default: 10).
- --width steuert die Breite des rechten Fensters (Sidebar oder LLM).
- --llm-force startet llm-front auch wenn llm_front_enabled deaktiviert ist.

Anhang:
- Siehe LEARN_BOOK.md fuer globale Begriffe und Pfade.
