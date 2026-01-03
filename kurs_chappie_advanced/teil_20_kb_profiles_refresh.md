# Kurs Teil 20: KB Profile und Refresh

## Ziel
Du verstehst KB Profile (docs vs code) und wie du KBs erneuerst.

## Warum das wichtig ist
Ein sauberes KB verbessert Antworten im deterministischen Interface.

## Schritt-fuer-Schritt
1) KB Dateien pruefen:
```bash
ls -la storage/llm
```
2) Docs-KB bauen:
```bash
python scripts/chappie_llm_train.py   --input storage/pipelines/<run_id>/teaching_units.jsonl   --output storage/llm/knowledge_base.jsonl --dedup
```
3) Code-KB bauen (optional):
```bash
python scripts/chappie_llm_train.py   --input storage/llm/chappie_code_units.jsonl   --output storage/llm/knowledge_base_code.jsonl --dedup
```
4) Settings pruefen:
```bash
rg -n "llm_interface_kb_" storage/settings.json
```

## Was du sehen solltest
- knowledge_base.jsonl in storage/llm/

## Mini-Uebung
Wechsle KB Profile in settings (docs -> code) und starte das llm-interface.

## Loesungsweg
- storage/settings.json: llm_interface_kb_profile setzen und dann llm-interface starten.

## Typische Probleme
- No input files: run_id falsch oder teaching_units fehlen

## Naechster Schritt
Teil 21: Interface Layers und Task Manager
