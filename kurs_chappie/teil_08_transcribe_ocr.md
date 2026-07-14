# Kurs Teil 08: Transcribe + OCR

## Ziel
Du extrahierst Text aus PDFs und ggf. Bildern.

## Warum das wichtig ist
Gute Transkription ist die Basis fuer saubere Teaching Units.

## Schritt-fuer-Schritt
1) Pipeline starten mit OCR:
```bash
python scripts/run_chappie.py --mode llm-pipeline   --pipeline-task "PDF OCR"   --pipeline-source example_input/   --pipeline-transcribe --pipeline-transcribe-ocr-pdf
```
2) Outputs im run_id Ordner ansehen.
3) OCR Sprache pruefen (default: eng, deu).

## Was du sehen solltest
- Transkripte/Extracts im Pipeline-Ordner

## Mini-Uebung
Vergleiche PDF-Text mit OCR-Ausgabe.

## Loesungsweg
```bash
rg -n "" storage/pipelines/<run_id> | head -n 5
```

## Typische Probleme
- OCR fehlt: tesseract installieren
- Sprache falsch: --pipeline-transcribe-ocr-lang setzen

## Naechster Schritt
Teil 09: Teaching Units
