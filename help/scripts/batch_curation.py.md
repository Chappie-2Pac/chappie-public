# scripts/batch_curation.py

Kurz:
- Batch-curate a source directory into inbox batches and run the pipeline per batch.

Zweck:
- Startskripte und Kommandozeilen-Tools.

Wie benutzen:
- Starte mit: python scripts/batch_curation.py --help

Wichtig:
- Achtung: loescht Quellen standardmaessig. Nutze --keep-source/--keep-staged, wenn du testen willst.
- `--train-arg` (repeatable) nimmt Options-Strings entgegen; die Parser-Vorverarbeitung kombiniert `--train-arg --seed=42` intern zu `--train-arg=--seed=42`, damit `argparse` keine Argument-fehlermeldung ausgibt.


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
