# scripts/run_chappie.py

Kurz:
- Chappie Core – Runtime Entry Point

Zweck:
- Startskripte und Kommandozeilen-Tools.

Wie benutzen:
- Starte mit: python scripts/run_chappie.py --help

Wichtig:
- Haupteinstieg fuer CLI, Workflows, Pipeline und Diagnosen.
- Wichtigster Schalter ist --mode (z.B. cli, workflow, llm-pipeline).
- Neuer Modus: log-report (macht aus JSONL-Logs einen menschlich lesbaren Report).
- log-report nutzt --log-report-run-id oder --log-report-events (optional: --log-report-output, --log-report-hang-minutes).
- Standard ist GPU-Only; --allow-cpu erlaubt CPU-Fallback.
- Pipeline-Transcribe nutzt standardmaessig device=cuda, falls nichts anderes gesetzt ist.
- Ohne --allow-cpu wird bei fehlender GPU abgebrochen; mit --allow-cpu gibt es nur eine Warnung.
- Bei Resume/Recovery koennen Benchmark-Empfehlungen angewendet werden.


Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
