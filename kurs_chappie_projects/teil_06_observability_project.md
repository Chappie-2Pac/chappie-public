# Kurs Projekt 06: Observability (Logs + Status)

## Ziel
Logs und Statusfiles lesen und einfache Fehlerquellen erkennen.

## Warum das wichtig ist
Fehlerdiagnose geht nur mit klaren Logs und Statusfiles.

## Schritt-fuer-Schritt
1) Pipeline run_id oeffnen und Status lesen:
```bash
cat storage/pipelines/<run_id>/pipeline_status.json
```
2) Summary lesen:
```bash
cat storage/pipelines/<run_id>/pipeline_summary.json
```
3) Security Events pruefen:
```bash
tail -n 5 storage/logs/security_events.jsonl
```
4) Human Summary lesen (falls vorhanden):
```bash
tail -n 20 storage/logs/human_summary.log
```

## Erfolgskriterien
- Status und Summary sind klar
- Security Events sind lesbar

## Mini-Uebung
Finde den letzten Fehler oder Warnhinweis im Summary.

## Loesungsweg
- In pipeline_summary.json nach "error" oder "warnings" suchen.

## Naechster Schritt
Praxis: Wende diese Checks nach jedem groesseren Run an.

## Beispiel-Output (gekuerzt, kann abweichen)

```text
status: completed
warnings: 0
errors: 0
last_security_event: access_guard_initialized
```

## Checkliste (Abschluss)

- pipeline_status.json lesbar
- pipeline_summary.json lesbar
- security_events.jsonl enthaelt Eintraege
