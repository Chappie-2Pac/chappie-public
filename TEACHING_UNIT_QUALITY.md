# Teaching-Unit-Qualität und Reparatur

## Grundsatz

Teaching Units werden zuerst repariert und geprüft. Ein Datensatz wird nicht allein wegen
einer Längenüberschreitung verworfen. Harte Zeichenlimits werden durch lesbare Segmentierung
mit Herkunftsmetadaten ersetzt.

## Generator

`scripts/build_teaching_units.py` verwendet bei Eingaben bevorzugt Absatz-, Satz- und
Wortgrenzen. Bei begrenzten Ausgaben bleiben die Datensätze erhalten; sie enthalten dann:

- `output_truncated: true`
- `output_truncation_reason: max_output_chars`
- `input_boundary_safe: true`
- `output_boundary_safe: true`

Diese Markierungen sind für spätere menschliche oder lokale kuratorische Prüfung gedacht.

## Prüfung

```bash
python3 scripts/validate_teaching_units.py \
  --input teaching_units.jsonl \
  --report teaching_units.validation.json
```

Der Validator verändert die Eingabedatei nicht. `status: review` bedeutet, dass mindestens
ein Datensatz geprüft werden muss; es bedeutet nicht automatisch, dass der Datensatz Müll ist.

## Custom-LLM-Reparatur

Für bereits exportierte Einheiten ist die Reparatur absichtlich separat und nicht-destruktiv:

```bash
python3 custom-llm-lab/data_curator/repair_training_units.py \
  --input custom-llm-lab/data_curator/final_train.jsonl \
  --output /tmp/final_train.repaired.jsonl \
  --report /tmp/final_train.repair-report.json
```

Die Originaldatei bleibt unverändert. Lange Texte werden segmentiert, Marker wie `...` oder
`[truncated]` werden zur Prüfung gemeldet und nicht automatisch entfernt.
## Trainingsvertrag

Der finale Mistral-Export verwendet `training_mode: self_supervised_continuation`
und ein bewusst leeres `output`. Die lokalen Trainer in
`scripts/train_transformers.py` und `scripts/train_unsloth.py` ignorieren dieses
Metadatenfeld beim Laden, formatieren aber `instruction` und `input` als
kausalen Text und verwerfen keine gültigen Datensätze. Das ist kein
response-only-SFT: Der Loss liegt auf dem formatierten Text.

Vor einer späteren Trainingsfreigabe kann dieser Vertrag offline geprüft werden:

```sh
python3 scripts/validate_training_contract.py \
  --input work/quality_master_20261101_final/12_mistral_accepted.jsonl \
  --report work/quality_master_20261101_final/16_training_contract.json
```

Die Prüfung lädt weder Modelle noch Tokenizer und führt kein Training aus.
