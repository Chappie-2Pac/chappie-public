# Curation Playbook (Chat Logs + Downloads)

## Ziele
- Chat-Log-Historie in Teaching-Units umwandeln.
- Downloads in Batches kuratieren, Teaching-Units bauen, danach vorsichtig leeren.
- Pipeline-Outputs auf externem Speicher (z.B. NVMe) ablegen.

## Vorbereitung
- Stelle sicher, dass `.venv/bin/python` genutzt wird.
- Optionaler Workspace-Root: `storage/settings.json` -> `pipeline_workspace_root`.
- Externer Curator (Full-Pipeline): `./custom-llm-lab/data_curator` (falls vorhanden), sonst `~/Downloads/custom-llm-lab/data_curator`.

## Chat Logs -> Teaching Units
1) Exportiere den Chat-Log als Text oder JSON (Role-Prefix Format):
   - `User: ...`
   - `Assistant: ...`

2) Units erzeugen:
   ```
   python scripts/chatlog_to_units.py \
     --input /path/to/chatlog.txt \
     --output storage/inbox/chat_logs/chat_units.jsonl
   ```

3) Pipeline aus Units starten:
   ```
   python scripts/run_units_pipeline.py \
     --units storage/inbox/chat_logs/chat_units.jsonl \
     --task "Chat Log Units" \
     --quality-min-chars 10
   ```

## Downloads -> Teaching Units (Batch)
- Standard-Workflow mit `batch_curation.py`:
  ```
  python scripts/batch_curation.py --source ~/Downloads --mode move
  ```
- Vorsichtig testen (kleiner Batch, keine Quelle loeschen):
  ```
  python scripts/batch_curation.py \
    --source ~/Downloads \
    --mode move \
    --batch-size 50 \
    --max-batches 1 \
    --keep-source
  ```
- Wenn alles stabil ist: Batch-Loop ohne Limit (loescht Downloads nach Abschluss):
  ```
  python scripts/batch_curation.py --source ~/Downloads --mode move
  ```
  Alternativ sicher: zuerst `--mode symlink --keep-source`, danach Umzug in Papierkorb.

## Papierkorb-Flow (sicheres Verschieben)
- Nach kompletter Verarbeitung der Downloads die Quellen per Manifest verschieben:
  ```
  python scripts/cleanup_sources.py \
    --manifest storage/inbox/downloads/<batch>/inbox_manifest.json \
    --move-sources --move-dest Papierkorb/downloads_YYYYMMDD \
    --source-root ~/Downloads --confirm
  ```
- Erst nach menschlicher Pruefung manuell endgueltig loeschen.

## Externer Speicher / Jetson NVMe
- Pipeline-Workspace umleiten:
  ```
  python scripts/run_chappie.py --mode llm-pipeline --pipeline-workspace-root /mnt/nvme/pipelines
  ```
- Alternativ in `storage/settings.json` setzen:
  ```
  "pipeline_workspace_root": "/mnt/nvme/pipelines"
  ```
- Teaching-Units vom Jetson zurueckkopieren (Training hier):
  ```
  rsync -av --progress jetson:/mnt/nvme/pipelines/<run_id>/training_ready_units.jsonl \
    storage/inbox/jetson_units/
  ```

## Hinweise
- `batch_curation.py` kann System-Pakete via apt installieren (ffmpeg, ocrmypdf, tesseract).
- Bereits gestagte Dateien werden standardmaessig uebersprungen (`--no-skip-processed` deaktiviert).
- OCR fuer PDFs ist optional: `--skip-ocr`.
- Nach jedem Batch pruefe `storage/pipelines/<run_id>/eval_report.json`.
