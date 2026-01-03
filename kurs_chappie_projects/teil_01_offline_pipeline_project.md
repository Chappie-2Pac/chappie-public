# Kurs Projekt 01: Offline Pipeline (lokale Daten)

## Ziel
Eine komplette Offline-Pipeline laufen lassen (ohne Internet) und die Outputs verstehen.

## Warum das wichtig ist
Offline-Pipelines sind sicher, reproduzierbar und ideal fuer den Einstieg.

## Schritt-fuer-Schritt
1) Lokalquelle festlegen:
- Nutze example_input/ oder einen eigenen Ordner mit PDFs.
2) Pipeline starten (scan + manifest + transcribe optional):
```bash
python scripts/run_chappie.py --mode llm-pipeline   --pipeline-task "Offline Local"   --pipeline-source example_input/   --pipeline-step scan --pipeline-step manifest
```
3) Outputs pruefen:
```bash
ls -la storage/pipelines
```
4) Letzten run_id Ordner oeffnen und Summary lesen.

## Erfolgskriterien
- pipeline_manifest.json und pipeline_summary.json vorhanden
- Keine Netzwerkzugriffe

## Mini-Uebung
Finde in pipeline_summary.json den Status und die Dauer.

## Loesungsweg
```bash
last=$(ls -1t storage/pipelines | head -n 1)
cat storage/pipelines/$last/pipeline_summary.json
```

## Naechster Schritt
Projekt 02: Teaching Units und KB

## Beispiel-Output (gekuerzt, kann abweichen)

```text
[Pipeline] Task: Offline Local
[Pipeline] Steps: scan, manifest
[Pipeline] Status: completed
[Pipeline] Summary: storage/pipelines/<run_id>/pipeline_summary.json
```

## Checkliste (Abschluss)

- pipeline_manifest.json vorhanden
- pipeline_status.json vorhanden
- pipeline_summary.json vorhanden
- keine Netzwerkzugriffe notwendig
