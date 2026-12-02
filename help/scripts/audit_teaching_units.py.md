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

Nach einer Stichprobenprüfung kann eine explizite Rubrik-Datei ergänzt werden:

```json
{
  "unit_id": {
    "decision": "accept",
    "dimensions": {
      "source_faithfulness": "pass",
      "specificity": "pass",
      "completeness": "pass",
      "no_invented_claims": "pass",
      "duplicate_free": "pass"
    },
    "notes": "Kurzbegruendung"
  }
}
```

Sie wird mit `--manual-review review.json` geladen. Fehlende Dimensionen oder
`reject` halten den Audit bewusst auf `review`.

Der Bericht unterscheidet emittierte Quellen von Dateien, die wegen leerem
Inhalt, Mindestlaenge, Dateigroesse oder nicht erlaubter Endung uebersprungen
wurden. Bekannte kurze Kurs-/Plattform-Stubs (z.B. `Coming Soon`, reine
Download-/Video-/Ressourcenverweise oder unbeantwortete Fragen) werden dabei
als `intentional_non_teaching_stub` mit einer engen Klassifikation erfasst;
unbekannte kurze Dateien bleiben `below_min_chars`. Neben der Rohabdeckung
weist der Bericht deshalb `content_coverage` nach Ausschluss dieser explizit
begruendeten Nicht-Lehrinhalte aus. Eine deterministische Stichprobe wird fuer
menschliche semantische Pruefung abgelegt; vorhandene Rubrik-Entscheidungen
werden mit den Unit-IDs reproduzierbar im Bericht verknuepft. Lexikalische
Uebereinstimmung ist dabei nur Evidenz und kein Beweis fuer faktische oder
semantische Richtigkeit.
