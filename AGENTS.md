# Chappie Codex Guide

## Project summary
Chappie is a layered, GPU-first orchestration system for LLM data pipelines, workflows,
and deterministic LLM interface flows. It is non-autonomous by design and gates
network actions through Access Guard.

## Primary entrypoints
- User-facing runtime launcher: scripts/run_chappie_tmux.py
- Internal dispatcher (called by the launcher): scripts/run_chappie.py
- Pipeline core: workflows/data_curation_pipeline.py
- Security gate: chappie_core/access_guard.py
- Settings defaults: chappie_core/settings_store.py
- Jetson deploy helper: scripts/jetson_deploy.py

## Repo map (high level)
- chappie_core/: core services (access guard, settings, pipeline builder, recovery)
- interfaces/: CLI + UI layers (menus, status, help content)
- workflows/: pipeline + YAML workflow engine
- scripts/: entrypoints and utilities
- memory/: STM/MTM/LTM and persistence
- reasoning/: planning, verification, RKC logic
- custom-llm-lab/: external data curator (full pipeline only)
- tests/: pytest suite

## Safety and policy
- Keep the system non-autonomous: no network actions without explicit user intent.
- Preserve GPU-first behavior (no silent CPU fallback).
- If core modules change, Access Guard may require a rekey on next run.

## Session limits
- Do not optimize around Codex session windows, `5h` limits, or weekly usage limits.
- Prefer maximum useful progress per session: finish the real technical slice, validate it, and avoid artificial early stops.

## Runtime data and large artifacts
- storage/ is runtime-only and not versioned.
- Models, weights, caches, and generated datasets must stay out of Git.
- Example configs live as storage/*.example.json.

## Common commands
- python scripts/run_chappie_tmux.py -- --mode cli
- python scripts/run_chappie_tmux.py -- --mode workflow
- python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-source data/ --pipeline-auto-verify
- python scripts/diagnostics.py

## Onboarding quickstart (3 commands)
- python scripts/bootstrap_chappie.py
- source .venv/bin/activate
- python scripts/diagnostics.py

## Docs map (read order)
- README.md (overview + main modes + examples)
- CHAPPIE_LOGIC.md (architecture + pipeline logic)
- BENUTZER_DOKUMENTATION.md (user flows)
- ENTWICKLER_DOKUMENTATION.md (dev internals)
- final_plan.md (roadmap + phase state)
- Anmerkungen_des_Benutzers-erst-READ_ME.md-lesen.md (user priorities)
- CONTEXT_CAPSULE.md / STATUS_AUDIT.md (latest snapshot + audit)

## Large run checklist
- Confirm free disk space; pipelines write to storage/pipelines/<run_id>/
- Use --performance-preset max-performance for large media runs
- Keep denylist up to date (scripts/build_media_denylist.py)
- Monitor pipeline_summary.json + pipeline_events.jsonl for bottlenecks
- Cleanup after big runs: python scripts/pipeline_cleanup.py --confirm --keep-last 2 --min-age-hours 24

## Presets and refinement
- Local refinement: scripts/run_refine_local.sh (Mistral 7B 4bit default)
- Monitor refine progress: scripts/monitor_refine_progress.py
- Full-pipeline teaching is deterministic and works offline; historical
  Ollama extractor files are private archive code, unsupported, and excluded
  from the public release.

## Troubleshooting quick hits
- PDFs: ensure pdftotext is installed; missing => empty extracts
- GPU: verify with nvidia-smi and scripts/diagnostics.py
- Access Guard rekey after core module changes: CHAPPIE_ACCESS_REKEY=1

## Tests
- pytest
- python testsuite.py

## When adding features
- Update help content in interfaces/help_content.py if user-facing behavior changes.
- Update docs if new flags, modes, or pipeline steps are introduced.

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
