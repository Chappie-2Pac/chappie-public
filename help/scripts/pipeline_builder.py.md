# scripts/pipeline_builder.py

Kurz:
- Interaktive Pipeline-Planung + Auto-Preflight.

Zweck:
- Erzeugt Pipeline-Pläne aus Anfragen, Quellen, Templates und Presets.
- Validiert Konfigurationen, zeigt Warnungen und kann den Plan sofort starten.

Wie benutzen:
- Ohne Argumente startet die TUI (TTY erkannt) mit Template-Auswahl, Quellen, Suchbegriffen und Features.
  - Presets lassen sich optional mit `--pipeline-preset` anfügen (z.B. `accuracy-max,train-unsloth`).
  - Die Vorschau zeigt, welche Einstellungen vom Preset gegenüber den Defaults abweichen.
  - Auto-Preflight läuft standardmäßig; bei Fehlern kannst du abbrechen oder fortsetzen.
- CLI-Mode (z.B. in Skripten): `python scripts/pipeline_builder.py --request "LLM training" --source data/ --mode full --pipeline-preset accuracy-max`.
- Templates können mit `--template <key>` ausgewählt werden (siehe chappie_core/pipeline_builder.py).

Wichtig:
- Die TUI fragt beim Pipeline-Shortcut außerdem, ob der Template-Builder verwendet werden soll, bevor eine Quelle abgefragt wird.
- Preset-Vorschau zeigt nur die geänderten Felder gegenüber den Default-Presets; so erkennst du schnell, was ein Preset umstellt.
- Wird ein Template aktiv, fügt der Builder optional `--pipeline-step` oder Extra-Args hinzu (z.B. `--pipeline-train-stub`).
- Die Vorschau und Alternativen lassen sich mit `--json` inspizieren (ideal für Automatisierung).

Anhang:
- Mehr zur Pipeline-Logik in `BENUTZER_DOKUMENTATION.md` und `ENTWICKLER_DOKUMENTATION.md`.
