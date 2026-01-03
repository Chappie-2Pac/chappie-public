# Kurs Teil 02: Core + Security Vollreferenz

## Ziel
Du verstehst alle Core-Module und Security-Verzahnung.

## Schritt-fuer-Schritt
1) Oeffne die Core-Dateien:
- chappie_core/access_guard.py
- chappie_core/access_guard_ca.py
- chappie_core/network_policy.py
- chappie_core/log_router.py
- chappie_core/module_integrity.py
- chappie_core/error_reporting.py
- chappie_core/recovery.py
- chappie_core/session_state.py
2) Lies die Hilfe-Dateien dazu in help/chappie_core/.
3) Notiere pro Datei: Zweck, Inputs, Outputs, Side-Effects.

## Vollstaendigkeits-Check (Scope)
- Access Guard + AG-CA verstanden
- Network Policy Regeln klar
- Log Router und Error Policy verlinkt
- Integrity + Capsules verstanden

## Hooks und Verbindungen
- Access Guard -> Network Policy -> Fetch/Pipeline/Hub
- Error Policy -> Recovery -> session_state
- Module Integrity -> security_events.jsonl

## Uebung
Skizziere den Flow: Netzwerk-Request -> Guard -> Policy -> Log.

## Naechster Schritt
Teil 03: Pipelines, Workflows, Training
