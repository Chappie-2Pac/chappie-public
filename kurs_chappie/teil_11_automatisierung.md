# Kurs Teil 11: Automatisierung mit Todo Runner

## Ziel
Du fuehrst mehrere Tasks automatisch aus.

## Warum das wichtig ist
Todo Runner spart Zeit und organisiert laengere Laeufe.

## Schritt-fuer-Schritt
1) Todo Plan ansehen:
```bash
cat storage/todo/pipeline_todo.json
```
2) Todo Runner starten:
```bash
python scripts/chappie_todo.py --max-parallel 2 --skip-gpu
```
3) Logs lesen:
```bash
ls -la storage/todo/logs
```

## Was du sehen solltest
- Tasks laufen nacheinander
- Logs werden geschrieben

## Mini-Uebung
Suche im Log nach "completed".

## Loesungsweg
```bash
last=$(ls -1t storage/todo/logs | head -n 1)
rg -n "completed" storage/todo/logs/$last
```

## Typische Probleme
- GPU busy: --skip-gpu oder settings anpassen

## Naechster Schritt
Teil 12: Deploy Grundlagen
