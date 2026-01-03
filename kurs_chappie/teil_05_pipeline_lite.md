# Kurs Teil 05: Pipeline Lite

## Ziel
Du laesst eine lokale Pipeline ohne externe Tools laufen.

## Warum das wichtig ist
Lite Mode ist der sichere Einstieg, weil er ohne Download auskommt.

## Schritt-fuer-Schritt
1) Pipeline starten (scan + manifest):
```bash
python scripts/run_chappie.py --mode llm-pipeline   --pipeline-task "Example Scan"   --pipeline-source example_input/   --pipeline-step scan --pipeline-step manifest
```
2) Pipeline-Ordner oeffnen:
```bash
ls -la storage/pipelines
```
3) Im letzten run_id Ordner die Summary lesen.

## Was du sehen solltest
- pipeline_manifest.json
- pipeline_status.json
- pipeline_summary.json

## Mini-Uebung
Vergleiche pipeline_status.json und pipeline_summary.json.

## Loesungsweg
```bash
last=$(ls -1t storage/pipelines | head -n 1)
cat storage/pipelines/$last/pipeline_status.json
cat storage/pipelines/$last/pipeline_summary.json
```

## Typische Probleme
- Quelle leer: Pfad example_input/ pruefen

## Naechster Schritt
Teil 06: Pipeline Full
