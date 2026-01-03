# Kurs Teil 07: Harvest Basics

## Ziel
Du nutzt den Harvest Wizard fuer Suche ohne Download.

## Warum das wichtig ist
Harvest ist die sichere Bruecke zwischen Internet und Pipeline.

## Schritt-fuer-Schritt
1) CLI starten und harvest tippen.
2) Suchbegriff eingeben (z.B. "LLM advanced").
3) Download deaktivieren (nur Suche).
4) Ergebnisse ansehen:
```bash
ls -la storage/pipelines/<run_id>
```
5) search_results.json oeffnen.

## Was du sehen solltest
- Search-Results Datei
- Kein Download, wenn deaktiviert

## Mini-Uebung
Finde 3 Treffer und lies Titel + Quelle.

## Loesungsweg
```bash
rg -n "title|url" storage/pipelines/<run_id>/search_results.json
```

## Typische Probleme
- Suche blockiert: Access Guard + network_policy pruefen

## Naechster Schritt
Teil 08: Transcribe + OCR
