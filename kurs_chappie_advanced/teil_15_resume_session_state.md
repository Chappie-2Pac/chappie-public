# Kurs Teil 15: Resume und Session State

## Ziel
Du verstehst, wie Chappie Laeufe fortsetzt.

## Warum das wichtig ist
Resumable Pipelines sparen Zeit und verhindern Datenverlust.

## Schritt-fuer-Schritt
1) Session State pruefen:
```bash
ls -la storage/session_state.json
```
2) Resume Command nutzen:
```bash
python scripts/run_chappie_continue.py
```
3) Auto-Resume deaktivieren (falls noetig):
```bash
python scripts/run_chappie.py --mode llm-pipeline --pipeline-no-auto-resume ...
```

## Was du sehen solltest
- session_state.json mit last run
- Resume Command funktioniert

## Mini-Uebung
Lies session_state.json und finde run_id.

## Loesungsweg
```bash
cat storage/session_state.json
```

## Typische Probleme
- Keine session_state.json: erst einen Lauf starten

## Naechster Schritt
Teil 16: Access Guard CA und Zertifikate
