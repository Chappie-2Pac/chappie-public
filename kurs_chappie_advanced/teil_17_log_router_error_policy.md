# Kurs Teil 17: Logs und Error Policy

## Ziel
Du verstehst, wo Logs liegen und wie Fehler gehandhabt werden.

## Warum das wichtig ist
Debugging ohne Logs kostet Zeit. Error Policy steuert das Verhalten bei Fehlern.

## Schritt-fuer-Schritt
1) Log-Ordner ansehen:
```bash
ls -la storage/logs
```
2) Human Summary lesen (wenn vorhanden):
```bash
tail -n 20 storage/logs/human_summary.log
```
3) Security Events lesen:
```bash
tail -n 5 storage/logs/security_events.jsonl
```
4) Error Policy in settings pruefen:
```bash
rg -n "error_policy" storage/settings.json
```

## Was du sehen solltest
- human_summary.log oder security_events.jsonl
- error_policy Konfiguration

## Mini-Uebung
Finde den letzten security_event Eintrag.

## Loesungsweg
```bash
tail -n 1 storage/logs/security_events.jsonl
```

## Typische Probleme
- Logs fehlen: zuerst einen Run starten

## Naechster Schritt
Teil 18: Module Integrity und Capsules
