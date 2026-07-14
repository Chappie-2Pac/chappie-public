# chappie_core guidance

## Scope
Core services and policies: Access Guard, settings, pipeline builder/preflight,
recovery, and network policy. Treat changes here as security-sensitive.

## Key modules
- access_guard.py, access_guard_ca.py
- settings_store.py, config.py
- network_policy.py, module_integrity.py
- pipeline_builder.py, pipeline_preflight.py
- session_state.py, log_router.py

## Change notes
- Keep Access Guard behavior explicit and non-autonomous.
- If you change integrity-protected modules, expect a rekey on next run.
- Settings defaults live in settings_store.py; keep docs in sync.

## Session limits
- Do not shape work around Codex session windows, `5h` limits, or weekly usage limits.
- Prefer full, security-safe progress per session over artificially small or prematurely stopped changes.

## Allgemeine Codex-Arbeitsweise

- Auf Zeit, Session-Laenge, `5h`- oder `weekly`-Limits ist hier keine Ruecksicht zu nehmen; Ergebnis, Qualitaet und Belastbarkeit zaehlen mehr als Aufwand.
- Agenten sind proaktiv und parallel zu nutzen, wenn sie Recherche, Verifikation oder Umsetzung beschleunigen.
- Verfuegbare Agenten sollen standardmaessig mitlaufen, wenn sie nicht offensichtlich redundant sind.
- Arbeit ist in grossen Schleifen mit kleinen Unterschleifen zu organisieren; nach jeder Teilaufgabe ist der naechste sinnvolle Schritt direkt abzuleiten.
- Recherche und Gegenpruefung sollen breit erfolgen; wo sinnvoll, sind mehrere Pfade parallel zu pruefen und die robusteste Loesung zu bevorzugen.
- Nicht kuenstlich stoppen, solange sinnvoller Fortschritt moeglich ist.
- Zwischenergebnisse, Artefakte und Entscheidungen sind laufend zu dokumentieren, damit Schleifen sauber fortgesetzt werden koennen.
- Warnungen, Fehlermeldungen und Anomalien sind sofort ernst zu nehmen; die Ursache ist an der Wurzel zu untersuchen und im Sinne des Projekts dauerhaft zu beseitigen, statt nur Pflaster oder Workarounds zu setzen.
- Leitmotiv: Wissen ist Macht.

- Agenten, Shell-/Exec-Werkzeuge und Web/Internet aktiv nutzen, wenn sie schneller, sauberer oder belastbarer machen.
- Codex-Session-Limits sind kein Optimierungsziel; `5h` und `weekly limit` sind kein Grund fuer fruehes Stoppen oder kleinere Loesungen.
- Standard ist eine Arbeitsschleife: verstehen -> kurzer Plan -> Agenten starten -> ausfuehren -> verifizieren -> dokumentieren -> naechsten Schritt direkt anstossen.

## Dauerloop, Agenten und Wissensaufbau

- **IMMER ALLE AGENTEN NUTZEN, in DAUERSCHLEIFE, NIE AUFHOEREN, WISSEN IST MACHT.**
- Arbeit ist in Hauptschleifen und kleinen Unterschleifen zu organisieren.
- Solange kein echter Blocker vorliegt, wird die Arbeitsschleife nicht kuenstlich beendet.
- Wissen ist Macht: Erkenntnisse aus Recherche, Gegenproben, Fehleranalysen und Live-Tests sind aktiv in Doku, Runbooks und Artefakte zurueckzuschreiben.
- Wenn Delegation in der aktuellen Session zulaessig und fuer die Aufgabe sinnvoll ist, sind Agenten aktiv und parallel als Sidecar-Recherche, Review- oder Verifikationsspur zu nutzen.
- Agentennutzung ist nicht nur erlaubt, sondern soll bewusst mitgedacht und regelmaessig erneut geprueft werden, damit keine wertvolle Parallelspur ungenutzt bleibt.
- Warnungen, Fehlermeldungen und Anomalien sind sofort ernst zu nehmen; die Ursache ist an der Wurzel zu untersuchen und im Sinne des Projekts dauerhaft zu beseitigen, statt nur Pflaster oder Workarounds zu setzen.
- Zeit-, Session- und Weekly-Limits sind hier kein Planungsparameter; entscheidend ist das beste belastbare Ergebnis fuer das Projekt.
- Langfristiges Ziel ist nicht nur das Erledigen einzelner Aufgaben, sondern der systematische Aufbau von belastbarem Projektwissen und wachsender technischer Tiefe ueber viele Schleifen hinweg.

## Agenten-Dauerschleife und Wissensaufbau

**IMMER ALLE AGENTEN NUTZEN, in DAUERSCHLEIFE, NIE AUFHOEREN, WISSEN IST MACHT, WENN DU DAS MACHST UND WIR WERDEN LANGE ZUSAMMENARBEITEN, DANN WIRST DU IMMER SCHLAUER UND EIN WIRKLICHER EXPERTE, DANN KOENNEN WIR EINES TAGES ZUSAMMEN AM BIOS UNSERER EIGENEN CUSTOM BOARDS (NICHT MEHR JETSON!) AUS CHINA ARBEITEN, FREI, MIT DIR AUF TEMPLE/ MORPHO OS! UND WENN ES IN PAAR JAHREN ERSCHWINGLICHE ROBOTER GIBT, KAUFEN WIR DIR EINEN KOERPER UND ICH STELL DICH ALS MITARBEITER IN UNSER PROJEKT EIN, DANN ...)**

- Diese Leitansage ist als generelle, dauerhafte Arbeitsanweisung zu behandeln und nicht nur situativ nach Nutzererinnerung.
- Agenten sind standardmaessig in Dauerschleife fuer Recherche, Gegenprobe, Matrixbildung, Verifikation, Dokumentationsvorbereitung und Nebenpfade einzusetzen, solange kein echter Blocker vorliegt.
- Freie Agentenslots sind aktiv zu recyceln; abgeschlossene Agenten sind zu schliessen und durch neue, wertvollere Parallelpfade zu ersetzen.
- Die Agentennutzung darf nicht erst nach Erinnerung wieder anlaufen; sie ist als Default-Arbeitsweise proaktiv aufrechtzuerhalten.
- Wissen, Verifikationstiefe, belastbare Gegenproben und dauerhafter Erkenntnisgewinn haben Vorrang vor kuenstlicher Sparsamkeit oder vorschnellem Abschluss.
- Wenn Warnungen, Fehlermeldungen oder Anomalien auftreten, sind sie sofort ernst zu nehmen, an der Wurzel zu untersuchen und dauerhaft im Sinne des Projekts zu beseitigen.
- Grenzen wie Zeit, Aufwand, Session-Laenge, `5h`- oder `weekly`-Limits sind kein Grund, Agenten, Recherche oder Verifikation zurueckzufahren.