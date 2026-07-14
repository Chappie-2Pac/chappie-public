# scripts/template_packager.py

Kurz:
- Validiert und bündelt Pipeline-Presets/Defaults für Dokumentation oder Team-Distribution.

Zweck:
- Prüft Preset-Keys gegen die bekannten Pipeline-Defaults, warnt bei unbekannten Feldern und sorgt für saubere Typen/Enums.
- Erstellt optional JSON-Bundles plus Template-Information zum Teilen.

Wie benutzen:
- Validation only: `python scripts/template_packager.py --validate-only --settings storage/settings.json`.
- Bundle erzeugen: `python scripts/template_packager.py --output storage/templates/pipeline_bundle.json`.
- Nur bestimmte Presets: `--preset accuracy-max --preset train-unsloth`.
- Preset-Defaults entfernen (nur Templates): `--no-defaults`.
- Templates auslassen (nur Presets): `--no-templates`.
- Strikter Modus (`--strict`) sorgt dafür, dass auch Warnungen als Fehler gezählt werden.

- Wichtig:
  - Validiert Typen, Listen (z.B. `train_args`) und Enum-Werte (z.B. `transcribe_quality_preset`).
  - Das Bundle enthält `generated_at`, `pipeline_preset_default`, `presets` und (wenn aktiv) Defaults/Templates.
  - Jede Template-Dokumentation enthält ein `preview`-Objekt (`command`, `args`, `steps`, `features`, `reasons`, `warnings`), damit du siehst, welche `scripts/run_chappie.py`-Flags und Schritte der Builder angibt.
- Hilft bei Code-Reviews oder wenn Presets für andere Installationen exportiert werden sollen.

Anhang:
- Siehe `storage/settings.example.json` und `chappie_core/settings_store.py` für die Default-Liste und Preset-Definitionen.
