# Kurs Teil 01: Einstieg und Orientierung

## Ziel
Du lernst, wie Chappie startet, wie die CLI aufgebaut ist, und wie du dich sicher bewegst.

## Warum das wichtig ist
Chappie ist modular und viele Funktionen liegen hinter Menues und Befehlen. Wer hier sicher startet,
spart spaeter viel Zeit und vermeidet Fehler.

## Voraussetzungen
- Projekt liegt in /home/christoph/Dokumente/chappie-work
- Python ist verfuegbar

## Schritt-fuer-Schritt
1) Ins Projekt wechseln:
```bash
cd /home/christoph/Dokumente/chappie-work
```
2) CLI starten:
```bash
python scripts/run_chappie.py --mode cli
```
3) Startmenue oeffnen:
```text
start
```
4) Hilfe anzeigen:
```text
help
```
5) Ein Thema ansehen (Beispiel A):
```text
help.A
```
6) Sauber beenden:
```text
exit
```

## Was du sehen solltest
- Ein Begruessungstext
- Statusleiste mit Basisinfos
- Startmenue mit Buchstaben-Shortcuts

## Mini-Uebung
Tippe `start`, navigiere mit einer Zahl oder einem Buchstaben, und gehe mit `back` zurueck.

## Loesungsweg
- `start` -> eine Option waehlen -> `back` -> `exit`

## Typische Probleme
- CLI startet nicht: `python scripts/diagnostics.py` ausfuehren
- Kein Prompt: Terminal geschlossen oder falscher Ordner

## Naechster Schritt
Teil 02: Ordnerstruktur und Speicher
