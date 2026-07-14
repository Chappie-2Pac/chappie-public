# Kurs Teil 14: Pipeline Builder und Preflight

## Ziel
Du baust Pipeline-Vorschlaege automatisch und pruefst sie vor dem Start.

## Warum das wichtig ist
Builder spart Zeit und Preflight verhindert Fehler vor dem Lauf.

## Schritt-fuer-Schritt
1) Templates auflisten:
```bash
python scripts/pipeline_builder.py --list-templates
```
2) Plan vorschlagen (ohne Ausfuehrung):
```bash
python scripts/pipeline_builder.py --request "PDF scan" --source example_input/   --preflight
```
3) Optional JSON-Ausgabe:
```bash
python scripts/pipeline_builder.py --request "PDF scan" --source example_input/   --preflight --json
```

## Was du sehen solltest
- Ein Vorschlags-Plan mit Command-Line
- Preflight Report mit ok/warn/error

## Mini-Uebung
Finde die Command-Zeile im Vorschlag.

## Loesungsweg
- Suche im Builder-Output nach der Zeile "Command:".

## Typische Probleme
- Preflight Error: Pfade oder Tools pruefen

## Naechster Schritt
Teil 15: Resume und Session State
