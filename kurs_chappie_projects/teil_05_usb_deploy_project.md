# Kurs Projekt 05: USB Deploy (lokaler Transport)

## Ziel
Chappie via USB vorbereiten und Deploy ausfuehren.

## Warum das wichtig ist
USB Deploy ist der sicherste Weg, wenn SSH nicht verfuegbar ist.

## Schritt-fuer-Schritt
1) USB mount finden (z.B. /run/media/<user>/USB)
2) Deploy Plan anzeigen:
```bash
python scripts/jetson_deploy.py --print-plan
```
3) Deploy ausfuehren:
```bash
python scripts/jetson_deploy.py --transport local --target-root /run/media/<user>/USB/chappie --execute
```

## Erfolgskriterien
- Dateien liegen auf dem USB
- scripts/run_chappie.py ist vorhanden

## Mini-Uebung
Pruefe die Datei auf dem USB:
```bash
ls -la /run/media/<user>/USB/chappie/scripts/run_chappie.py
```

## Naechster Schritt
Projekt 06: Observability

## Beispiel-Output (gekuerzt, kann abweichen)

```text
[Deploy] transport=local
[Deploy] target=/run/media/<user>/USB/chappie
[Deploy] OK: code sync
```

## Checkliste (Abschluss)

- deploy plan erzeugt
- USB Ziel enthaelt scripts/run_chappie.py
- sync ohne Fehler abgeschlossen
