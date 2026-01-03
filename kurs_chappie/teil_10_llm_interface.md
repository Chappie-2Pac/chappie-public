# Kurs Teil 10: Deterministische LLM-Interface

## Ziel
Du nutzt die KB, ohne ein Frontend-LLM.

## Warum das wichtig ist
Das deterministische Interface ist schnell, stabil und nachvollziehbar.

## Schritt-fuer-Schritt
1) KB trainieren:
```bash
python scripts/chappie_llm_train.py --input storage/pipelines/<run_id>/teaching_units.jsonl
```
2) Settings pruefen: llm_interface_use_kb=true.
3) Interface testen:
```bash
python scripts/run_chappie.py --mode llm-interface --llm-prompt "Status?"
```
4) Knowledge Hits lesen.

## Was du sehen solltest
- Knowledge Hits im Output
- Antwort ist deterministisch

## Mini-Uebung
Stelle eine Frage zu einem bekannten Dokument.

## Loesungsweg
- KB trainieren, dann eine Frage stellen und auf Knowledge Hits achten.

## Typische Probleme
- Kein KB: Pfad in settings pruefen

## Naechster Schritt
Teil 11: Automatisierung
