# scripts/evaluate_review_agreement.py

Vergleicht zwei unabhaengige Reviewer-Dateien. Der Evaluator veraendert keine
Teaching Units und simuliert keine menschliche Bewertung. Er blockiert bei
fehlenden IDs oder Dimensionen, fremdem Packet-/Evidenz-Hash, zu kleiner
Stichprobe, zu wenigen Controls, niedriger Cohen-Kappa oder nicht
adjudizierten Differenzen.

Gold-Gate-Aufruf:

```bash
python3 scripts/evaluate_review_agreement.py \
  --packet <gold_packet.json> \
  --records <quality_filtered.jsonl> \
  --review-a <review_a.json> \
  --review-b <review_b.json> \
  --control-gold <control_gold.json> \
  --report <agreement.json> \
  --mode human-gate
```

Der Standard-Gate verlangt 220 gemeinsame Packet-Items, davon 200 reale
Nicht-Control-Units und 20 Controls, sowie mindestens 0.80 Cohen-Kappa fuer
Entscheidungen und jede Rubrikdimension. `diagnostics`
ist nur fuer technische/automatisierte Gegenproben; `human-gate` verlangt
`--records` und `--control-gold`, die `input_sha256`-Bindung des Packets, identische
`records_sha256`-Werte, `evidence_mode=full_jsonl_record` und
`reviewer_kind=human_independent`. Auch ein bestandener Agreement-Bericht ist
kein Beweis fachlicher Wahrheit und keine automatische Release-Freigabe.
Der Auswerter lädt dabei alle Packet-IDs aus der Volltextdatei, prüft die
Quellen-/Ausgabepräfixe und verwirft akzeptierte oder verworfene Einträge ohne
`full_jsonl_record`-Evidenz bzw. mit gekürzter Evidenz.

Bei verbleibenden Entscheidungs- oder Rubrikdifferenzen kann eine dritte,
unabhaengige Adjudication-Datei mit `--adjudication <adjudication.json>`
gebunden werden. Sie muss mit demselben Packet und derselben Volltext-JSONL
erzeugt werden.
