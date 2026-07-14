# Deterministic Training Adapter (Plan)

## Ziel
Ein reproduzierbarer Trainingspfad fuer Chappie, der:
- **Soft deterministic**: versucht deterministische Settings, warnt bei Abweichungen.
- **Hard deterministic**: erzwingt deterministische Algorithmen (Fehler bei Nicht-Determinismus).
- **Auditierbar** bleibt (Seeds, Hashes, Flags im Report).

## Geltungsbereich (Phase B/C Schnittstelle)
- Training-Skripte (Unsloth/Transformers) bekommen eine gemeinsame Determinismus-Schicht.
- Training Adapter (`chappie_core/training_adapter.py`) exportiert deterministische Run-Metadaten.
- Pipeline Reports bekommen deterministische Hinweise (seed, determinism mode).

## Stufe 1 (done)
1) **CLI-Flags** fuer Determinismus in `train_unsloth.py` und `train_transformers.py`.
2) **Determinism Hook** (Seed + Torch Flags + CUBLAS_WORKSPACE_CONFIG).
3) **Report-Erweiterung**: determinism mode + seed + Trainings-Args.

## Stufe 2 (done)
1) **Deterministic Sampler**: feste Reihenfolge, stabile Packing/Batching.
2) **DataLoader Policy**: `num_workers=0`, `pin_memory=False`, `persistent_workers=False` (optional).
3) **Reproduzierbarer Train-Export**: `training_export.json` mit Hashes, Args, Versions.

## Stufe 3 (Phase C)
1) **Deterministic Test Harness**: Golden-Set Tests fuer Trainingsergebnisse.
2) **Run Diff**: Seeds/Hash/Metric Diffs pro Training.
3) **Strict Mode CI**: optionaler Testlauf mit `--determinism=hard`.

## Risiken / Hinweise
- Hard deterministic kann langsam sein und bei nicht-deterministischen CUDA-Kernels fehlschlagen.
- `PYTHONHASHSEED` sollte vor Prozessstart gesetzt werden (wir warnen).
- Flash-Attention/xFormers koennen schneller sein, sind aber nicht immer deterministisch.

## Default Empfehlung
- **Overnight-Run**: `--determinism=soft` + `--seed=42`.
- **Debug/Regression**: `--determinism=hard` + kleiner Datensatz.

## Aktueller Stand
- Training-Report schreibt determinism/seed und Engine-Report-Details.
- `train-curriculum` Preset nutzt `--determinism=soft` + `--seed=42`.
- DataLoader Defaults greifen im Determinismus-Modus (Workers/Pin/Persistent).
