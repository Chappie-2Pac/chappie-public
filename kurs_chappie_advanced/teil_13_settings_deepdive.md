# Kurs Teil 13: Settings Deep Dive

## Ziel
Du verstehst, wie Settings, Presets und Defaults zusammenwirken.

## Warum das wichtig ist
Falsche Defaults fuehren zu falschen Pipelines. Gute Defaults sparen Zeit und Fehler.

## Schritt-fuer-Schritt
1) Settings Datei lesen:
```bash
cat storage/settings.json
```
2) Wichtige Bereiche finden:
- workflow_defaults
- pipeline_defaults
- reasoning_mode
- todo_*
3) CLI Settings Menue ansehen:
```text
settings
```
4) Preset testen:
```text
preset human
```
5) Preset zurueckstellen:
```text
preset balanced
```

## Was du sehen solltest
- Settings enthalten Defaults fuer Workflow und Pipeline
- Preset aendert CLI Verhalten

## Mini-Uebung
Finde pipeline_defaults.download_max_bytes und todo_max_parallel.

## Loesungsweg
```bash
rg -n "download_max_bytes|todo_max_parallel" storage/settings.json
```

## Typische Probleme
- Preset nicht aktiv: CLI neu starten

## Naechster Schritt
Teil 14: Pipeline Builder und Preflight
