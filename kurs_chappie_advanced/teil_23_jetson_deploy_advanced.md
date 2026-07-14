# Kurs Teil 23: Jetson Deploy Advanced

## Ziel
Du erstellst Deploy-Plans und passt Sync-Regeln an.

## Warum das wichtig ist
Deploy muss wiederholbar und schnell sein, ohne unnoetigen Ballast.

## Schritt-fuer-Schritt
1) Deploy Plan in Datei schreiben:
```bash
python scripts/jetson_deploy.py --write-plan storage/jetson/deploy_plan.json
```
2) Excludes pruefen:
```bash
rg -n "jetson_sync_excludes" storage/settings.json
```
3) Deploy mit lokalen Transport vorbereiten:
```bash
python scripts/jetson_deploy.py --transport local --target-root /run/media/<user>/USB/chappie --print-plan
```

## Was du sehen solltest
- deploy_plan.json
- Exclude Liste aktiv

## Mini-Uebung
Erstelle einen minimalen Plan ohne storage sync.

## Loesungsweg
```bash
python scripts/jetson_deploy.py --no-storage --print-plan
```

## Typische Probleme
- SSH nicht erreichbar: nutze transport local

## Naechster Schritt
Teil 24: Scaling und Parallelisierung
