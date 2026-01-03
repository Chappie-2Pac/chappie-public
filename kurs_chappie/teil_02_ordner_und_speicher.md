# Kurs Teil 02: Ordnerstruktur und Speicher

## Ziel
Du verstehst, wo Chappie seine Daten speichert und wie du Outputs findest.

## Warum das wichtig ist
Pipelines, Logs und Wissen liegen an festen Orten. Wer diese kennt, kann Fehler schneller finden.

## Ordnerkarte (kurz)
- chappie_core/: Kernlogik
- interfaces/: CLI/UI
- workflows/: Pipelines/Workflows
- scripts/: Startpunkte
- storage/: Laufzeitdaten

## Schritt-fuer-Schritt
1) Pipeline-Ordner anzeigen:
```bash
ls -la storage/pipelines
```
2) Letzten Lauf oeffnen (run_id):
```bash
ls -la storage/pipelines/<run_id>
```
3) Wichtige Dateien verstehen:
- pipeline_manifest.json: Zustand + Outputs
- pipeline_status.json: Live-Status
- pipeline_summary.json: Abschlussbericht
4) Logs ansehen:
```bash
ls -la storage/logs
```
5) Todo-Plan ansehen:
```bash
cat storage/todo/pipeline_todo.json
```

## Was du sehen solltest
- Mindestens ein run_id Ordner
- Mindestens eine Log-Datei

## Mini-Uebung
Finde den letzten run_id Ordner und lies pipeline_summary.json.

## Loesungsweg
```bash
last=$(ls -1t storage/pipelines | head -n 1)
cat storage/pipelines/$last/pipeline_summary.json
```

## Typische Probleme
- Kein run_id: erst eine Pipeline laufen lassen (Teil 05)

## Naechster Schritt
Teil 03: Sicherer Modus (Access Guard)
