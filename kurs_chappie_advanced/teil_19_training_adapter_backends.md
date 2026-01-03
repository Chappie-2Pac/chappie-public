# Kurs Teil 19: Training Adapter und Backends

## Ziel
Du verstehst, wie Training Engines eingebunden werden.

## Warum das wichtig ist
Training kann je nach Hardware wechseln. Adapter halten das flexibel.

## Schritt-fuer-Schritt
1) Training Adapter ansehen:
```bash
rg -n "TrainingEngine|_default_engines" chappie_core/training_adapter.py
```
2) Verfuegbare Engines merken: stub, unsloth, transformers, nemo.
3) Pipeline mit stub Engine testen:
```bash
python scripts/run_chappie.py --mode llm-pipeline --pipeline-train-engine stub   --pipeline-task "Train Stub" --pipeline-source example_input/ --pipeline-step train
```

## Was du sehen solltest
- stub wird gewaehlt, wenn keine GPU Engine vorhanden ist

## Mini-Uebung
Finde den Default Engine Namen.

## Loesungsweg
- In training_adapter.py: resolve_engine() pruefen (auto -> unsloth oder stub).

## Typische Probleme
- GPU Engine nicht gefunden: scripts/train_unsloth.py fehlt oder GPU nicht bereit

## Naechster Schritt
Teil 20: KB Profile und Refresh
