# scripts/review_teaching_packet.py

Interaktiver, nicht-promotender Human-Review fuer ein
`teaching-unit-review-v1`-Packet. Fuer die echte Gold-Abnahme muss die
vollstaendige JSONL-Evidenz mit `--records` geladen werden; Packet und
Evidenz werden per SHA-256 gebunden.

```bash
python3 scripts/review_teaching_packet.py \
  --input <gold_packet.json> \
  --records <quality_filtered.jsonl> \
  --output <review_a.json> \
  --reviewer reviewer-a
```

`a`/`r` waehlt die Entscheidung, danach werden alle fuenf
Rubrikdimensionen mit `p`/`f` bewertet. `q` oder EOF speichert nur den
letzten vollstaendigen Zwischenstand; es wird keine Teilentscheidung
geschrieben. Eine akzeptierte Unit braucht fuenfmal `pass`; `reject` braucht
mindestens eine `fail`-Dimension. Gekürzte Volltext-Evidenz wird angezeigt,
kann aber nicht als `accept` gespeichert werden. Die nachgeschaltete
Agreement-Pruefung prüft diese Verträge erneut.

Die Ausgabe ist als `human_independent` gekennzeichnet, veraendert aber weder
Packet noch Trainingsdaten und schaltet keine Promotion frei. Fuer einen
zweiten Reviewer eine andere ID und eine andere Ausgabedatei verwenden.
