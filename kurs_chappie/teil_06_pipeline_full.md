# Kurs Teil 06: Pipeline Full

## Ziel
Du verstehst Full Mode und planst einen sicheren Lauf.

## Warum das wichtig ist
Full Mode nutzt externe Curation und ist die Basis fuer Training.

## Schritt-fuer-Schritt
1) Pruefe, ob custom-llm-lab/ existiert:
```bash
ls -la custom-llm-lab
```
2) Full Mode starten (nur scan/manifest, kein Download):
```bash
python scripts/run_chappie.py --mode llm-pipeline   --pipeline-task "Full Local"   --pipeline-source example_input/   --pipeline-mode full   --pipeline-step scan --pipeline-step manifest
```
3) Summary lesen und merken, dass Full Mode aktiv war.

## Was du sehen solltest
- Summary zeigt mode=full

## Mini-Uebung
Notiere dir, welche Steps im Full Mode geplant werden.

## Loesungsweg
- In pipeline_summary.json unter steps nachsehen und notieren.

## Typische Probleme
- data_curator Fehler: venv/requirements pruefen

## Naechster Schritt
Teil 07: Harvest Basics
