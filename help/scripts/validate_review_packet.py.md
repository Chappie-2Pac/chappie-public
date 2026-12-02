# scripts/validate_review_packet.py

Struktureller Validator fuer ein Review-Packet. Er prueft Schema, stabile
IDs, Entscheidungen und die fuenf Review-Dimensionen. Semantische oder
fachliche Richtigkeit wird nicht bewertet.

```bash
python3 scripts/validate_review_packet.py \
  --input <gold_packet.json> \
  --report <gold_packet.validation.json> \
  --require-resolved
```

`--require-resolved` meldet offene `pending`-Entscheidungen als Fehler. Der
`retain` ist nur mit fuenfmal `pass` gueltig; `reject` bzw. `repair` brauchen
mindestens eine `fail`-Dimension. Der
Report bleibt bei Fehlern oder offenen Entscheidungen `promotion: blocked`;
auch ein strukturell gueltiges Packet ersetzt weder zwei unabhaengige Human-
Reviews noch die Agreement-Auswertung.
