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

QUALITY_MODEL="$ROOT/storage/models/mistralai__Mistral-7B-Instruct-v0.3"
SPEED_MODEL="$ROOT/storage/models/Qwen__Qwen2.5-3B-Instruct"

REFINE_PRESET="${REFINE_PRESET:-quality}"
MODEL_ID="${LOCAL_MODEL_ID:-}"

if [ -z "$MODEL_ID" ]; then
  if [ "$REFINE_PRESET" = "speed" ]; then
    if [ -d "$SPEED_MODEL" ]; then
      MODEL_ID="$SPEED_MODEL"
    elif [ -d "$QUALITY_MODEL" ]; then
      MODEL_ID="$QUALITY_MODEL"
    fi
  else
    if [ -d "$QUALITY_MODEL" ]; then
      MODEL_ID="$QUALITY_MODEL"
    elif [ -d "$SPEED_MODEL" ]; then
      MODEL_ID="$SPEED_MODEL"
    fi
  fi
fi

if [ -z "$MODEL_ID" ]; then
  echo "No local model found. Set LOCAL_MODEL_ID or download a model to storage/models." >&2
  exit 1
fi

LANGS="${REFINE_LANGS:-en}"
QUANTIZATION="${REFINE_QUANT:-4bit}"
MAX_GPU_MEMORY_GB="${MAX_GPU_MEMORY_GB:-6}"
WORKERS="${REFINE_WORKERS:-1}"
MAX_NEW_TOKENS="${MAX_NEW_TOKENS:-}"
MAX_OUTPUT_CHARS="${MAX_OUTPUT_CHARS:-}"
TEMPERATURE="${TEMPERATURE:-}"
THINKING_MODE="${THINKING_MODE:-}"

case "$REFINE_PRESET" in
  speed)
    MAX_NEW_TOKENS="${MAX_NEW_TOKENS:-600}"
    MAX_OUTPUT_CHARS="${MAX_OUTPUT_CHARS:-4000}"
    TEMPERATURE="${TEMPERATURE:-0.1}"
    THINKING_MODE="${THINKING_MODE:-fast}"
    ;;
  quality|*)
    MAX_NEW_TOKENS="${MAX_NEW_TOKENS:-1000}"
    MAX_OUTPUT_CHARS="${MAX_OUTPUT_CHARS:-8000}"
    TEMPERATURE="${TEMPERATURE:-0.1}"
    THINKING_MODE="${THINKING_MODE:-adaptive}"
    ;;
esac

timestamp="$(date +%Y%m%d_%H%M%S)"
LOG_FILE="$PIPELINE_DIR/refine_local_${timestamp}.log"

echo "Input:   $INPUT_PATH"
echo "Output:  $OUTPUT_PATH"
echo "Log:     $LOG_FILE"
echo "Model:   $MODEL_ID"
echo "Preset:  $REFINE_PRESET"
echo "Langs:   $LANGS"
echo "Quant:   $QUANTIZATION"
echo "Workers: $WORKERS"

PYTHONUNBUFFERED=1 python "$ROOT/scripts/refine_teaching_units.py" \
  --input "$INPUT_PATH" \
  --output "$OUTPUT_PATH" \
  --provider transformers \
  --model-id "$MODEL_ID" \
  --device auto \
  --quantization "$QUANTIZATION" \
  --max-gpu-memory-gb "$MAX_GPU_MEMORY_GB" \
  --max-new-tokens "$MAX_NEW_TOKENS" \
  --max-output-chars "$MAX_OUTPUT_CHARS" \
  --temperature "$TEMPERATURE" \
  --thinking-mode "$THINKING_MODE" \
  --languages "$LANGS" \
  --workers "$WORKERS" \
  --resume \
  "$@" \
  | tee -a "$LOG_FILE"
