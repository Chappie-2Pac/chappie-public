#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PIPELINE_DIR=""
if [ $# -ge 1 ]; then
  if [[ "$1" != -* ]]; then
    PIPELINE_DIR="$1"
    shift
  fi
fi

if [ -z "$PIPELINE_DIR" ]; then
  latest_path="$(ls -td "$ROOT"/storage/pipelines/*/teaching_units.jsonl 2>/dev/null | head -n 1 || true)"
  if [ -z "$latest_path" ]; then
    echo "No teaching_units.jsonl found under storage/pipelines." >&2
    exit 1
  fi
  PIPELINE_DIR="$(dirname "$latest_path")"
fi

INPUT_PATH="$PIPELINE_DIR/teaching_units.jsonl"
OUTPUT_PATH="$PIPELINE_DIR/teaching_units_refined.jsonl"

if [ ! -f "$INPUT_PATH" ]; then
  echo "Missing input: $INPUT_PATH" >&2
  exit 1
fi

if [ -z "${OPENAI_API_KEY:-}" ]; then
  echo "Set OPENAI_API_KEY before running." >&2
  exit 1
fi

MODEL_ID="${OPENAI_MODEL_ID:-${CODEX_MODEL_ID:-gpt-5-mini}}"
LANGS="${REFINE_LANGS:-en}"
REFINE_PRESET="${REFINE_PRESET:-quality}"
MAX_NEW_TOKENS="${MAX_NEW_TOKENS:-}"
MAX_OUTPUT_CHARS="${MAX_OUTPUT_CHARS:-}"
TEMPERATURE="${TEMPERATURE:-}"
OPENAI_API="${OPENAI_API:-responses}"
REFINE_WORKERS="${REFINE_WORKERS:-2}"
OPENAI_REQUEST_RETRIES="${OPENAI_REQUEST_RETRIES:-3}"
OPENAI_RETRY_BACKOFF="${OPENAI_RETRY_BACKOFF:-2}"

case "$REFINE_PRESET" in
  speed)
    MAX_NEW_TOKENS="${MAX_NEW_TOKENS:-600}"
    MAX_OUTPUT_CHARS="${MAX_OUTPUT_CHARS:-4000}"
    TEMPERATURE="${TEMPERATURE:-0.1}"
    ;;
  quality|*)
    MAX_NEW_TOKENS="${MAX_NEW_TOKENS:-1000}"
    MAX_OUTPUT_CHARS="${MAX_OUTPUT_CHARS:-8000}"
    TEMPERATURE="${TEMPERATURE:-0.1}"
    ;;
esac

timestamp="$(date +%Y%m%d_%H%M%S)"
LOG_FILE="$PIPELINE_DIR/refine_codex_mini_${timestamp}.log"

echo "Input:  $INPUT_PATH"
echo "Output: $OUTPUT_PATH"
echo "Log:    $LOG_FILE"
echo "Model:  $MODEL_ID"
echo "Langs:  $LANGS"
echo "Preset: $REFINE_PRESET"
echo "Workers: $REFINE_WORKERS"

PYTHONUNBUFFERED=1 python "$ROOT/scripts/refine_teaching_units.py" \
  --input "$INPUT_PATH" \
  --output "$OUTPUT_PATH" \
  --provider openai \
  --model-id "$MODEL_ID" \
  --openai-api "$OPENAI_API" \
  --openai-request-retries "$OPENAI_REQUEST_RETRIES" \
  --openai-retry-backoff "$OPENAI_RETRY_BACKOFF" \
  --max-new-tokens "$MAX_NEW_TOKENS" \
  --max-output-chars "$MAX_OUTPUT_CHARS" \
  --temperature "$TEMPERATURE" \
  --languages "$LANGS" \
  --workers "$REFINE_WORKERS" \
  --resume \
  "$@" \
  | tee -a "$LOG_FILE"
