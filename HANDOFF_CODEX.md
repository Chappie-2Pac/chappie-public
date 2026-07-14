# Codex Handoff: Chappie Pipeline Review

## Goal
Review pipeline behavior and errors for clean, deterministic teaching-unit generation for a target model like Mistral 7B Instruct v0.3. Verify improvements and identify regressions or missing tests, especially around transcribe + teach + RKC.

## Current context
- User runs pipeline from local sources (no internet search/download).
- Primary goal: transcribe media + PDFs + text, build teaching units, refine via Teach-LLM, then feed into Unsloth.
- Focus on robust filtering, stable GPU memory handling, and clean OCR output.

## Key changes in this branch
- Teach-LLM memory management: `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` is set for transformers (see `scripts/refine_teaching_units.py`).
- OCR: Tesseract OCR now reads text from the OCR PDF and strips `[OCR skipped ...]` lines; force OCR still happens when only skipped pages exist (see `scripts/transcribe_media.py`).
- Fast transcribe is now limited to audio/video inputs only; PDFs and text bypass pre-extract and go through the standard transcribe script (see `workflows/data_curation_pipeline.py`).
- Per-file transcribed outputs preserve source folder structure when possible (common-root relative paths), in both fast and standard transcribe paths.
- Auto-denylist uses the filtered scan index when filters are active (so `video_allowlist.txt` reflects deny patterns).
- Default denylist file support added via pipeline defaults and example settings.
- Fast-transcribe deny keywords expanded (includes teen/teenager).

## Run command template
Use per-file output:
```
python scripts/run_chappie.py --mode llm-pipeline \
  --pipeline-run-id <run_id> \
  --pipeline-performance-preset max-performance \
  --pipeline-search-provider none \
  --pipeline-source /home/christoph/Downloads/ \
  --pipeline-transcribe \
  --pipeline-transcribe-ocr-pdf \
  --pipeline-teach-llm \
  --pipeline-teach-llm-max-gpu-memory 5 \
  --pipeline-auto-verify \
  --no-run-settings
```

Monitor Teach-LLM progress:
```
python scripts/monitor_refine_progress.py \
  --input storage/pipelines/<run_id>/teaching_units.jsonl \
  --output storage/pipelines/<run_id>/teaching_units_refined.jsonl \
  --languages en \
  --interval 60
```

## Things to verify
- No GPU OOM during Teach-LLM (expect memory allocator env var to help).
- OCR PDFs no longer contain `[OCR skipped on page(s) ...]` in outputs.
- Fast-transcribe pre-extract logs should not appear for PDFs.
- Denylist patterns remove explicit content from scan + allowlist outputs.
- Per-file transcribe output stays in `transcribed_text/` and remains ordered/organized.

## Known risks / TODO
- If fast-transcribe ran and there are non-media entries in single-output mode, ensure transcribe output is appended (not overwritten). This is handled in the current patch.
- Consider preserving original source folder structure for transcribed outputs (currently uses flattened filenames).
- Validate that example settings (`storage/settings.example.json`) list all new defaults.
- Re-check `final_plan.md` alpha bullets for any missing pipeline steps.

## Files changed (high level)
- `scripts/refine_teaching_units.py`
- `scripts/transcribe_media.py`
- `workflows/data_curation_pipeline.py`
- `scripts/run_chappie.py`
- `chappie_core/settings_store.py`
- `storage/settings.example.json`
- docs updates in `BENUTZER_DOKUMENTATION.md`, `ENTWICKLER_DOKUMENTATION.md`, `interfaces/help_content.py`
