# Training-Unit-Reparatur

`repair_training_units.py` prüft JSONL-Trainingsexporte, ohne die Quelle zu
überschreiben. Einheiten über der Zielgröße werden an Absatz-, Satz- oder
Wortgrenzen in nachvollziehbare Segmente geteilt, ohne ein Zeichen des
Originaltexts zu entfernen. Verdächtige Endmarker wie
`...`, `…` oder `[truncated]` werden zur manuellen Prüfung markiert und nicht
automatisch gelöscht.

## Verbindlicher Contract

- `max_chars` muss eine Ganzzahl von mindestens `256` sein; ungültige Werte
  werden in allen öffentlichen Funktionen mit `ValueError` abgelehnt.
- Bei einer Segmentierung gilt exakt
  `"".join(segment["text"] for segment in output) == input_text`.
  Whitespace, Tabs, Zeilenumbrüche und Unicode-Zeichen werden nicht
  normalisiert oder entfernt. `len()` zählt Python-Zeichen, nicht UTF-8-Bytes.
- Jedes Segment bleibt höchstens `max_chars` Zeichen lang. Wenn eine
  Segmentierung nötig ist, bleibt das letzte Segment mindestens `200` Zeichen
  lang; die Schnittlogik verschiebt dafür die vorherige Grenze deterministisch.
- Fehlende, leere oder nicht-stringartige IDs werden stabil aus der JSONL-
  Zeilennummer gebildet. Doppelte Eingabe- oder Ausgabe-IDs werden fail-closed
  abgelehnt, bevor Output oder Report geschrieben werden.
- Input, Output und Report müssen unterschiedliche Dateien sein. Gleichheit
  sowie Symlink- und Hardlink-Aliase werden vor dem Lesen abgelehnt; die
  Eingabedatei bleibt dadurch byte-identisch.
- Die Statuswerte sind `invalid_text`, `empty_text`,
  `review_trailing_cut_marker`, `unchanged` und `segmented_without_loss`.
  Der JSON-Report mit `schema: 1` enthält aggregierte, überprüfbare Zähler über
  alle nichtleeren Eingabezeilen und erzeugten Output-Records sowie die
  verwendeten Input-/Output-Pfade.

Beispiel:

```sh
cd /home/tuxedo/Dokumente/chappie_git/custom-llm-lab/data_curator
python3 repair_training_units.py \
  --input final_train.jsonl \
  --output /tmp/final_train.repaired.jsonl \
  --report /tmp/final_train.repair-report.json \
  --max-chars 2048
```

Die Originaldatei bleibt unverändert. Erst der Report und eine nachgelagerte
fachliche Prüfung entscheiden, ob ein markierter Datensatz verworfen oder
repariert wird.

Der Contract ist ein lokaler Reparaturkern. Er registriert sich nicht in
`ki --doctor` oder `ki --quit` und übernimmt keine Quality-, Export-,
Provenance- oder Promotionentscheidung. Er wird von den Chappie-Quality-/
Export-Schleifen nur als untere, nicht-destruktive Reparaturfunktion importiert;
die darüberliegende Quality-/Exportentscheidung bleibt außerhalb dieses
Contracts. S25AF (Source-Span-Closure) und S25AJ (Training-Record-Felder) sind
separate W5-Verträge und werden hier weder erzeugt noch validiert.
