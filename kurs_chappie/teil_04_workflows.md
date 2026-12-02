# Kurs Teil 04: Workflows verstehen

## Ziel
Du fuehrst einen Workflow aus und findest sein Artifact.

## Warum das wichtig ist
Workflows sind reproduzierbare Aufgaben, die keine volle Pipeline brauchen.

## Schritt-fuer-Schritt
1) Beispiele ansehen:
```bash
ls -la workflows/examples
```
2) Einen Workflow starten:
```bash
python scripts/run_chappie.py --mode workflow --workflow-path workflows/examples/01_self_inspection.yaml
```
3) Artifact suchen:
```bash
ls -la storage/artifacts
```

## Was du sehen solltest
- Ein neues Artifact (JSON oder Report)

## Mini-Uebung
Oeffne das Artifact und finde die Zusammenfassung.

## Loesungsweg
```bash
last=$(ls -1t storage/artifacts | head -n 1)
rg -n "summary|status" storage/artifacts/$last
```

## Typische Probleme
- Pfad falsch: Workflow-Datei pruefen

## Naechster Schritt
Teil 05: Pipeline Lite
