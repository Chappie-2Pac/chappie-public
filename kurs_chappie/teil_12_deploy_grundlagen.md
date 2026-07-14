# Kurs Teil 12: Deploy Grundlagen (Jetson)

## Ziel
Du erzeugst einen Deploy-Plan und kopierst per USB.

## Warum das wichtig ist
Deploy ist der Weg von Entwicklung zu echtem Einsatz auf Jetson.

## Schritt-fuer-Schritt
1) Deploy Plan anzeigen:
```bash
python scripts/jetson_deploy.py --print-plan
```
2) USB Pfad finden (z.B. /run/media/<user>/USB)
3) Lokalen Deploy starten:
```bash
python scripts/jetson_deploy.py --transport local --target-root /run/media/<user>/USB/chappie --execute
```

## Was du sehen solltest
- Deploy-Plan listet Dateien und Ziele
- USB enthaelt kopierte Dateien

## Mini-Uebung
Pruefe auf dem USB, ob scripts/run_chappie.py vorhanden ist.

## Loesungsweg
```bash
ls -la /run/media/<user>/USB/chappie/scripts/run_chappie.py
```

## Typische Probleme
- Schreibrechte fehlen: chappie-work -> chappie sync pruefen

## Naechster Schritt
Praxis: Wiederhole Teil 05 bis 12 mit eigenen Daten.
