# Kurs Teil 01: Gesamtkarte (Architektur + Schichten)

## Ziel
Du verstehst die Gesamtarchitektur, die Schichten und die wichtigsten Verbindungen
(geeignet fuer Benutzer und Entwickler).

## Kernidee
Chappie ist ein Schichten-System: UI -> Orchestrierung -> Pipeline/Workflows -> Wissen -> Security -> Storage.

## Schritt-fuer-Schritt
1) Lies zuerst die Kern-Dokumente:
- README.md
- CHAPPIE_LOGIC.md
- final_plan.md
2) Zeichne die Schichten in einer kurzen Skizze (5-7 Boxen).
3) Ordne jedem Layer die zentralen Dateien zu.

## Vollstaendigkeits-Check (Scope)
- Alle Layer sind benannt
- Jedes Layer hat mindestens 3 Beispiel-Dateien
- Security und Storage sind explizit enthalten

## Wichtige Dateien (Startliste)
- scripts/run_chappie.py
- chappie_core/core.py
- chappie_core/access_guard.py
- workflows/data_curation_pipeline.py
- interfaces/cli.py

## Verzahnung (Kurz)
- run_chappie -> core -> access_guard -> network_policy
- CLI/Startmenue ruft Pipeline/Workflow/Tools auf
- Pipeline schreibt in storage/pipelines + artifacts

## Uebung
Beschreibe in 5 Saetzen, wie ein Pipeline-Run gestartet wird und welche Dateien entstehen.

## Naechster Schritt
Teil 02: Core + Security Vollreferenz
