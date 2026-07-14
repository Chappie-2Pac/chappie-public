# Kurs Teil 05: Vollstaendige Referenz (Inventory + Help)

## Ziel
Du deckst jede Datei, jedes Modul und jede Verbindung ab, ohne Luecken.

## Methode (komplett, ohne Auslassen)
1) Oeffne die Inventar-Dateien:
- CHAPPIE_INVENTORY.md
- CHAPPIE_INVENTORY.json
- CHAPPIE_INVENTORY.csv
2) Fuer jede Datei im Inventar gibt es eine help/ Erklaerung:
- help/<path>.md
3) Lies pro Datei die help-Seite und notiere:
- Klassen
- Funktionen
- Wichtige Variablen
- Inputs/Outputs
- Nebenwirkungen
4) Fuer Variablen und Globals:
- CHAPPIE_INVENTORY.json -> module_globals
- oder `scripts/symbol_index.py --include-globals`

## Werkzeuge
- Abhakliste: `kurs_chappie_complete/teil_05_checklist.md`
- Symbol-Index: `python scripts/symbol_index.py --format markdown --include-globals`

## Vollstaendigkeits-Check (Scope)
- Jede Datei aus CHAPPIE_INVENTORY ist abgehakt
- Jede help-Datei ist gelesen
- Alle Module sind mit mindestens 1 Satz erfasst

## Uebung
Waehle eine Datei aus CHAPPIE_INVENTORY und finde die passende help-Datei.

## Naechster Schritt
Wenn alles abgehakt ist, ist der Kurs vollstaendig abgeschlossen.
