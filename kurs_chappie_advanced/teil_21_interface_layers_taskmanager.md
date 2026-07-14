# Kurs Teil 21: Interface Layers und Task Manager

## Ziel
Du verstehst die UI Layers und wie Background Tasks verwaltet werden.

## Warum das wichtig ist
Parallel laufende Tasks muessen steuerbar bleiben, ohne dass die CLI blockiert.

## Schritt-fuer-Schritt
1) Interface Layer ansehen:
```bash
ls -la interfaces/layers
```
2) CLI starten und Tasks anzeigen:
```text
tasks
```
3) Task Log ansehen:
```text
task log <id>
```
4) Task stoppen:
```text
task stop <id>
```

## Was du sehen solltest
- Tasks erscheinen mit IDs
- Logs liegen in storage/tasks/

## Mini-Uebung
Starte einen Hintergrund-Task (z.B. pipeline) und sieh die Task-ID.

## Loesungsweg
- Task-ID steht im CLI Output: [Task] Started <id> (...)

## Typische Probleme
- Keine Tasks sichtbar: es laeuft kein Hintergrund-Task

## Naechster Schritt
Teil 22: Hub Server und Policy
