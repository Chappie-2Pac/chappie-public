# chappie_core/benchmark.py

Kurz:
- Einfache Benchmark- und Heuristik-Engine fuer Pipeline-Parameter.

Zweck:
- Schlaegt stabile Werte vor, falls GPU-Overload erkannt wurde.
- Aendert Werte vor dem Pipeline-Step (mit Empfehlungshinweis).

Wie benutzen:
- Wird von run_chappie (Pipeline) genutzt.
- Gibt `BenchmarkRecommendation` zurueck.

Wichtig:
- Aktuell Heuristik (kein Heavy-Benchmark).
- Laesst sich spaeter fuer echte Benchmarks erweitern.

Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
