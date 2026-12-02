# scripts/audit_teaching_units.py

Kurz:
- Prueft Quellenabdeckung, Provenienz und strukturelle Qualitaet eines
  Teaching-Unit-JSONL, ohne Eingabedateien zu veraendern.

Beispiel:

```bash
python scripts/audit_teaching_units.py \
  --units storage/pipelines/<run_id>/teaching_units.jsonl \
  --source-root <lokaler-quellenordner> \
  --report storage/pipelines/<run_id>/teaching_units.audit.json
```

Der Bericht unterscheidet emittierte Quellen von Dateien, die wegen leerem
Inhalt, Mindestlaenge, Dateigroesse oder nicht erlaubter Endung uebersprungen
wurden. Eine deterministische Stichprobe wird fuer menschliche semantische
Pruefung abgelegt. Lexikalische Uebereinstimmung ist dabei nur Evidenz und
kein Beweis fuer faktische oder semantische Richtigkeit.
