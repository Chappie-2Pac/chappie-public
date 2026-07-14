# Kurs Projekt 02: Teaching Units + Knowledge Base

## Ziel
Teaching Units erzeugen und eine Knowledge Base fuer das deterministische Interface bauen.

## Warum das wichtig ist
Teaching Units sind die Basis fuer spaetere Trainings und fuer das KB-Interface.

## Schritt-fuer-Schritt
1) Pipeline mit teach starten:
```bash
python scripts/run_chappie.py --mode llm-pipeline   --pipeline-task "Teach Units"   --pipeline-source example_input/   --pipeline-teach-llm --pipeline-quality
```
2) Teaching Units Datei finden:
```bash
rg -n "teaching_units" storage/pipelines -g "*.jsonl"
```
3) KB bauen:
```bash
python scripts/chappie_llm_train.py --input storage/pipelines/<run_id>/teaching_units.jsonl
```
4) LLM Interface testen:
```bash
python scripts/run_chappie.py --mode llm-interface --llm-prompt "Status?"
```

## Erfolgskriterien
- teaching_units.jsonl existiert
- knowledge_base.jsonl erstellt
- LLM Interface zeigt Knowledge Hits

## Mini-Uebung
Stelle eine Frage, die im PDF vorkommt, und suche Knowledge Hits.

## Loesungsweg
- Frage stellen und Output nach "Knowledge" lesen.

## Naechster Schritt
Projekt 03: Safe Harvest

## Beispiel-Output (gekuerzt, kann abweichen)

```text
[LLM Train] Input: storage/pipelines/<run_id>/teaching_units.jsonl
[LLM Train] Wrote: storage/llm/knowledge_base.jsonl
[LLM Interface] Knowledge hits: 1
```

## Checkliste (Abschluss)

- teaching_units.jsonl existiert
- knowledge_base.jsonl existiert
- llm-interface zeigt Knowledge Hits
