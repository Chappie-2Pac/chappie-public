# Kurs Teil 09: Teaching Units

## Ziel
Du verstehst, wie Teaching Units entstehen und wo sie liegen.

## Warum das wichtig ist
Teaching Units sind die Bausteine fuer Training und KB.

## Schritt-fuer-Schritt
1) Teach aktivieren:
```bash
python scripts/run_chappie.py --mode llm-pipeline   --pipeline-task "Teach"   --pipeline-source example_input/   --pipeline-teach-llm --pipeline-quality
```
2) Teaching Units suchen:
```bash
rg -n "teaching_units" storage/pipelines -g "*.jsonl"
```
3) Datei oeffnen und Struktur ansehen.

## Was du sehen solltest
- teaching_units.jsonl mit strukturierten Eintraegen

## Mini-Uebung
Zaehle die Anzahl der Eintraege in der Datei.

## Loesungsweg
```bash
wc -l storage/pipelines/<run_id>/teaching_units.jsonl
```

## Typische Probleme
- Datei leer: Quality/Eval Settings pruefen

## Naechster Schritt
Teil 10: Deterministische LLM-Interface
