# scripts/preflight_teaching_review_packet.py

Kurz:
- Fuehrt eine deterministische, nicht-promotende Vorpruefung eines
  `teaching-unit-review-v1`-Packets aus.
- Misst lexikalische Quellenstuetzung, Quellen-/Ausgabedeckung, leere oder
  gekuerzte Inhalte, Provenienzform, bestehende Quality-Flags und Duplikate.
- Schreibt keine Review-Entscheidungen und kann niemals Training oder Release
  freischalten; semantische und fachliche Richtigkeit bleiben menschliche
  Pruefung.

Beispiel:

```bash
python scripts/preflight_teaching_review_packet.py \
  --input <gold_packet.json> \
  --report <gold_packet.preflight.json>
```

`--require-no-risks` ist ein optionaler Triage-Fehlerausgang. Auch dann bleibt
`promotion` im Report immer `blocked`; ein Risiko ist ein Hinweis fuer die
Reviewer und kein automatisches Reject oder Accept.
