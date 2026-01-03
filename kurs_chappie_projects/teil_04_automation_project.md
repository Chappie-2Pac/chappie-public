# Kurs Projekt 04: Automatisierung (Builder + Todo)

## Ziel
Pipeline Builder nutzen und Tasks per Todo Runner ausfuehren.

## Warum das wichtig ist
Automatisierung spart Zeit und haelt Abläufe konsistent.

## Schritt-fuer-Schritt
1) Builder Vorschlag erzeugen:
```bash
python scripts/pipeline_builder.py --request "PDF scan" --source example_input/ --preflight
```
2) Todo Plan ansehen:
```bash
cat storage/todo/pipeline_todo.json
```
3) Todo Runner starten:
```bash
python scripts/chappie_todo.py --max-parallel 2 --skip-gpu
```

## Erfolgskriterien
- Builder zeigt einen Command
- Todo Runner schreibt Logs

## Mini-Uebung
Suche im letzten Todo-Log nach "completed".

## Loesungsweg
```bash
last=$(ls -1t storage/todo/logs | head -n 1)
rg -n "completed" storage/todo/logs/$last
```

## Naechster Schritt
Projekt 05: USB Deploy

## Beispiel-Output (gekuerzt, kann abweichen)

```text
Plan: PDF scan | mode=lite
Preflight: ok=3 warn=0 error=0
[Todo] Started 2 tasks
[Todo] completed: 2
```

## Checkliste (Abschluss)

- pipeline_builder zeigt Command
- preflight hat keine errors
- todo runner schreibt logs
