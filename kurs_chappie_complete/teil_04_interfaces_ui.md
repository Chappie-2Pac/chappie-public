# Kurs Teil 04: Interfaces, UI, Task Manager

## Ziel
Du verstehst die CLI, UI-Layer, Task Manager und LLM Interfaces.

## Schritt-fuer-Schritt
1) CLI lesen:
- interfaces/cli.py
- interfaces/start_menu.py
- interfaces/help_content.py
2) UI-Layer ansehen:
- interfaces/layers/
- interfaces/ui_theme.py
3) LLM Interfaces:
- interfaces/llm_interface.py
- interfaces/llm_booster.py
- interfaces/llm_front.py (deaktiviert)
4) Task Manager:
- chappie_core/task_manager.py

## Vollstaendigkeits-Check (Scope)
- Startmenue und Shortcuts verstanden
- Sidebar/Statusbar Layers bekannt
- LLM Front deaktiviert, deterministisches Interface aktiv

## Verzahnung
- CLI -> Task Manager -> Hintergrund-Tasks
- CLI -> LLM Interface -> KB
- UI-Layer -> Status + Pipeline Events

## Uebung
Starte eine Pipeline im Hintergrund und liste Tasks in der CLI.

## Naechster Schritt
Teil 05: Vollstaendige Referenz (Inventory + Help)
