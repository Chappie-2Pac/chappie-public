# Kurs Teil 16: Access Guard CA und Zertifikate

## Ziel
Du verstehst Zertifikate, Trust und Scopes in Access Guard.

## Warum das wichtig ist
Chappie kann nur sicher skalieren, wenn Zertifikate und Policies sauber sind.

## Schritt-fuer-Schritt
1) Settings fuer access_guard_ca lesen:
```bash
rg -n "access_guard_ca" storage/settings.json
```
2) Zertifikate ansehen:
```bash
ls -la storage/access_guard
```
3) Security Events auf Zertifikatsthemen pruefen:
```bash
rg -n "cert_" storage/logs/security_events.jsonl
```
4) Policy Report erzeugen:
```bash
python scripts/hub_policy_check.py
```

## Was du sehen solltest
- certs.jsonl mit Eintraegen
- Policy Report in storage/hub/policy_report.json

## Mini-Uebung
Zaehle die Anzahl der Zertifikate.

## Loesungsweg
```bash
wc -l storage/access_guard/certs.jsonl
```

## Typische Probleme
- Keine certs.jsonl: Access Guard noch nicht initialisiert

## Naechster Schritt
Teil 17: Logs und Error Policy
