# Kurs Teil 22: Hub Server und Policy

## Ziel
Du verstehst den Hub Server und die OS-Policy Checks.

## Warum das wichtig ist
Der Hub ist die Basis fuer Multi-Device Orchestrierung.

## Schritt-fuer-Schritt
1) Policy Check ausfuehren:
```bash
python scripts/hub_policy_check.py
```
2) Report lesen:
```bash
cat storage/hub/policy_report.json
```
3) Hub starten (lokal):
```bash
python scripts/chappie_hub.py --hub-host 127.0.0.1 --hub-port 8844
```

## Was du sehen solltest
- policy_report.json mit Ergebnissen
- Hub startet oder meldet OS-Block

## Mini-Uebung
Pruefe, ob localhost bind erlaubt ist.

## Loesungsweg
- policy_report.json lesen oder Hub-Log ansehen.

## Typische Probleme
- PermissionError beim Socket: OS Policy blockiert (nicht Chappie)

## Naechster Schritt
Teil 23: Jetson Deploy Advanced
