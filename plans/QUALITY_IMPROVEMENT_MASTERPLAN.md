# Masterplan: Teaching-Unit-Qualität ohne False-Flag-Ausschuss

## Ziel

Die lokale Datenpipeline soll Quellen treu bewahren, reparierbare Formatierungsfehler
beheben und nur nachweislich unbrauchbare Einheiten verwerfen. Jeder Durchlauf ist
nicht-destruktiv und reproduzierbar.

## Reihenfolge der Aufgaben

1. **Bestand und Hashes**
   Eingaben, Quellen, Datenfelder und unveränderte Original-Hashes erfassen.

2. **Semantisches Chunking**
   Absatz-, Überschriften-, Listen-, Satz- und Wortgrenzen verwenden; harte Schnitte nur
   als letzten Fallback zulassen.

3. **Provenienz**
   Quelle, Quell-Hash, Extraktionsmethode, Zeichenposition, Chunk-Index und Reparaturstatus
   an jeder reparierten Unit erhalten.

4. **Quellengestützte Reparatur**
   Vorhandene Quellen neu segmentieren, Formfeeds und eindeutig wiederholte Wasserzeichen
   vorsichtig behandeln und entfernte Artefakte protokollieren.

5. **Repair-aware Quality Gate**
   Kurze, offene, verrauschte oder fehlende Quellen markieren; nicht pauschal löschen.
   Nur leere/ungültige Datensätze dürfen automatisch abgelehnt werden.

6. **Duplikate und Sprache/Encoding**
   Exakte Duplikate entfernen oder markieren, Near-Duplicates nur zur Prüfung markieren,
   Unicode-/Kontrollzeichen und gemischte Schriften erfassen.

7. **Quellentreue und Kuratierung**
   Kuratierte Units gegen verfügbare Quelle/Excerpt prüfen. Keine neuen Fakten erzeugen.
   Unit-Typen nur deterministisch annotieren.

8. **Kleine Schleife**
   Zehn 10er-Batches deterministisch prüfen. Nach jedem Batch Reparatur, Gate,
   Gegenprüfung und Textverlustprüfung durchführen.

9. **Mittlere und große Schleife**
   100er-Stichprobe sowie vollständigen Bestand bearbeiten. Ergebnisse mit der kleinen
   Schleife vergleichen und Idempotenz über mindestens zwei Durchläufe prüfen.

10. **Abschluss und Promotionsempfehlung**
    Akzeptiert, Review und abgelehnt getrennt berichten. Keine automatische Promotion in
    Training, solange Textverlust, fehlende Provenienz oder ungeklärte Quellenfälle bestehen.

## Schleifenparameter

- Small: 10 Batches × 10 Einheiten
- Medium: 100 Einheiten
- Large: kompletter Bestand
- Seed: `20261101`
- Textlimit: 1.200 Zeichen für Quellchunks, 2.048 Zeichen für Exportsegmente
- Review-Grenze: 200 Zeichen

## Abbruchkriterien

Ein Durchlauf wird auf `review` gesetzt, wenn:

- Textverlust festgestellt wird,
- IDs nicht eindeutig sind,
- Quellen nicht auflösbar sind,
- ein Reparaturschritt nicht idempotent ist,
- oder ungeklärte Near-Duplicates auftreten.

Review bedeutet Prüfung, nicht automatisches Verwerfen.

## Erwartete Artefakte

Alle Laufartefakte werden außerhalb der Originaldateien in einem separaten Laufordner
gespeichert. Original-JSONL-Dateien werden nie überschrieben.
