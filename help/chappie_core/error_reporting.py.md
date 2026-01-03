# chappie_core/error_reporting.py

Kurz:
- Zentrales Error-Reporting fuer Fatal Errors.

Zweck:
- Strukturiert kritische Fehler und schreibt sie als JSONL.
- Liefert eine stabile Error-ID fuer spaetere Analyse.

Wie benutzen:
- Wird intern genutzt (Pipeline + run_chappie).
- Nutze `ErrorReporter.report_fatal(...)`, um ein `FatalErrorEvent` zu erzeugen.

Wichtig:
- Schreibt nach `storage/errors/fatal_errors.jsonl`.
- Schreibt zusaetzlich pro Run nach `storage/pipelines/<run_id>/fatal_errors.jsonl`.
- Best-effort: Logging darf nie den Fehlerfluss blockieren.

Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
