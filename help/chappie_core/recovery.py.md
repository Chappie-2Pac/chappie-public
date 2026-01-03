# chappie_core/recovery.py

Kurz:
- Recovery- und Capsule-Logik fuer GPU-Fehler und Neustarts.

Zweck:
- Speichert eine "Core Capsule" (Config + Settings) fuer Recovery.
- Zaehlt GPU-Overload-Fehler und setzt Recovery-Flags.

Wie benutzen:
- Wird intern von run_chappie und Pipeline genutzt.
- Erzeugt capsule_latest.json in storage/capsules/.

Wichtig:
- Enthält Heuristiken fuer GPU-Overload (z.B. CUDA OOM).
- Speichert recovery_state.json fuer Wiederherstellung.

Anhang:
- Siehe LEARN_BOOK.md fuer das globale Glossar, Pfade und Namen.
