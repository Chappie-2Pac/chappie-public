# scripts/quality_gate.py

Kurz:
- Quality gate for JSONL training datasets.

Zweck:
- Startskripte und Kommandozeilen-Tools.

Wie benutzen:
- Starte mit: python scripts/quality_gate.py --help
- Für Teaching Units kann `--min-output-support 0.5` schwach quellenbelegte
  `output`-Felder nach `review` routen.
- Der dabei erzeugte `teaching_unit_evidence`-Wert ist eine lexikalische
  Token-Überlappung, kein semantischer oder fachlicher Korrektheitsbeweis.


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
