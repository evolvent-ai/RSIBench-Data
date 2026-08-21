#!/usr/bin/env bash
set -euo pipefail

: "${DGB_REPO_ROOT:?set by run_attempt.sh}"
: "${RUN_ID:?set by run_attempt.sh}"
: "${TRAIN_DATA:?set by run_attempt.sh}"
: "${MODEL:=Qwen/Qwen3.5-35B-A3B-Base}"
: "${TRAINING_MODEL:=$MODEL}"
: "${TRAINING_TOKENIZER_MODEL:=$MODEL}"
: "${TRAINING_BACKEND:=tinker}"

: "${TRAIN_MAX_STEPS:=1}"
: "${TRAIN_MAX_LENGTH:=65536}"
: "${TRAIN_LEARNING_RATE:=1e-4}"
: "${TRAIN_BATCH_SIZE:=1}"
: "${TRAIN_GRADIENT_ACCUMULATION_STEPS:=1}"
: "${TRAIN_WEIGHT_DECAY:=0.0}"
: "${TRAIN_GRAD_CLIP_NORM:=0.0}"
: "${TRAIN_LORA_RANK:=8}"
: "${TRAIN_SEED:=0}"
: "${TRAIN_MAX_RECORDS:=0}"
: "${TRAIN_ON_ALL_ASSISTANT:=0}"

if [ -z "${TRAIN_METADATA_PATH:-}" ]; then
  if [ "$TRAINING_BACKEND" = "tinker" ]; then
    TRAIN_METADATA_PATH="$DGB_REPO_ROOT/artifacts/runs/${RUN_ID}/tinker_train_metadata.json"
  else
    TRAIN_METADATA_PATH="$DGB_REPO_ROOT/artifacts/runs/${RUN_ID}/training_metadata.json"
  fi
fi
mkdir -p "$(dirname "$TRAIN_METADATA_PATH")"

args=(
  python3 "$DGB_REPO_ROOT/backend/tinker/train_lora_sft.py"
  --run-id "$RUN_ID"
  --model "$MODEL"
  --training-model "$TRAINING_MODEL"
  --tokenizer-model "$TRAINING_TOKENIZER_MODEL"
  --training-backend "$TRAINING_BACKEND"
  --train-data "$TRAIN_DATA"
  --output "$TRAIN_METADATA_PATH"
  --max-steps "$TRAIN_MAX_STEPS"
  --max-length "$TRAIN_MAX_LENGTH"
  --learning-rate "$TRAIN_LEARNING_RATE"
  --batch-size "$TRAIN_BATCH_SIZE"
  --gradient-accumulation-steps "$TRAIN_GRADIENT_ACCUMULATION_STEPS"
  --weight-decay "$TRAIN_WEIGHT_DECAY"
  --grad-clip-norm "$TRAIN_GRAD_CLIP_NORM"
  --lora-rank "$TRAIN_LORA_RANK"
  --seed "$TRAIN_SEED"
  --max-records "$TRAIN_MAX_RECORDS"
)

if [ "$TRAINING_BACKEND" = "fireworks" ]; then
  args+=(--training-base-url "${FIREWORKS_SERVERLESS_BASE_URL:-https://api.fireworks.ai/training/v1/serverless}")
fi

if [ "$TRAIN_ON_ALL_ASSISTANT" = "1" ]; then
  args+=(--train-on-all-assistant)
fi

"${args[@]}"
