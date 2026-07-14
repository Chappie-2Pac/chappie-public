# Kurs Teil 24: Scaling und Parallelisierung

## Ziel
Du verstehst, wie Todo Runner parallelisiert und GPU respektiert.

## Warum das wichtig ist
Parallelisierung spart Zeit, darf aber die GPU nicht ueberlasten.

## Schritt-fuer-Schritt
1) Todo Settings ansehen:
```bash
rg -n "todo_" storage/settings.json
```
2) Max-Parallel setzen (optional):
```text
settings
```
3) Todo Runner mit Limit starten:
```bash
python scripts/chappie_todo.py --max-parallel 2 --skip-gpu-if-busy
```

## Was du sehen solltest
- GPU Tasks werden geskippt, wenn GPU busy
- Parallelitaet ist begrenzt

## Mini-Uebung
Setze todo_max_parallel auf 2 und fuehre einen kurzen Todo Run aus.

## Loesungsweg
- settings.json anpassen oder im CLI settings aendern, dann `chappie_todo.py` starten.

## Typische Probleme
- GPU Tasks laufen trotzdem: todo_skip_gpu_if_busy pruefen

## Naechster Schritt
Advanced Kurs abgeschlossen: wiederhole Module mit realen Daten.
