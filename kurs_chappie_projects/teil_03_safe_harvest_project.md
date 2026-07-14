# Kurs Projekt 03: Safe Harvest (Suche ohne Download)

## Ziel
Internet-Suche ueber Harvest Wizard testen, ohne Downloads zu starten.

## Warum das wichtig ist
Du lernst sichere Internet-Inputs, ohne unkontrollierte Downloads.

## Schritt-fuer-Schritt
1) CLI starten und harvest tippen.
2) Suchbegriff eingeben (z.B. "LLM advanced").
3) Download deaktivieren.
4) search_results.json ansehen.

## Erfolgskriterien
- search_results.json vorhanden
- Kein Download gestartet

## Mini-Uebung
Finde 3 Quellen und notiere Titel + URL.

## Loesungsweg
```bash
rg -n "title|url" storage/pipelines/<run_id>/search_results.json
```

## Naechster Schritt
Projekt 04: Automatisierung

## Beispiel-Output (gekuerzt, kann abweichen)

```text
[Harvest] search_provider: duckduckgo
[Harvest] downloads: 0
[Harvest] outputs: search_results.json
```

## Checkliste (Abschluss)

- search_results.json vorhanden
- downloads bleiben deaktiviert
- Access Guard erlaubt nur HTTPS
