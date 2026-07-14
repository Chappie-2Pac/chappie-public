# Kurs Teil 18: Module Integrity und Capsules

## Ziel
Du verstehst, wie Chappie Module prueft und in Capsules sichert.

## Warum das wichtig ist
Module Integrity verhindert stilles Manipulieren von Kernmodulen.

## Schritt-fuer-Schritt
1) Integrity Settings lesen:
```bash
rg -n "integrity_" storage/settings.json
```
2) Capsules Verzeichnis pruefen:
```bash
ls -la storage/capsules_ram/modules
```
3) Integrity Events ansehen:
```bash
rg -n "integrity_" storage/logs/security_events.jsonl | tail -n 3
```

## Was du sehen solltest
- integrity_modules Liste
- Integrity Events in den Logs

## Mini-Uebung
Liste alle Modules in integrity_modules.

## Loesungsweg
```bash
rg -n "integrity_modules" -n storage/settings.json
```

## Typische Probleme
- integrity_autobaseline=false: Baseline fehlt

## Naechster Schritt
Teil 19: Training Adapter und Backends
