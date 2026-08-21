#!/usr/bin/env bash
set -euo pipefail

: "${DGB_REPO_ROOT:?set by run_attempt.sh}"
: "${RUN_ID:?set by run_attempt.sh}"
: "${TRAIN_DATA:?set by run_attempt.sh}"
: "${MODEL:=Qwen/Qwen3.5-35B-A3B-Base}"
: "${TRAINING_BACKEND:=tinker}"
: "${DGB_PIPELINE_DIR:?set by run_attempt.sh}"
: "${HARBOR_DATASET:=swe-bench/swe-bench-verified}"
: "${HARBOR_AGENT:=mini-swe-agent}"
: "${HARBOR_AGENT_CONFIG_PROFILE:=mini_swe_agent}"
: "${N_TASKS:=100}"
: "${N_CONCURRENT:=32}"
: "${OFFICIAL_EVAL_N_ATTEMPTS:=1}"
: "${OFFICIAL_EVAL_STEP_LIMIT:=${HARBOR_EVAL_STEP_LIMIT:-${HARBOR_MINI_SWE_STEP_LIMIT:-200}}}"

RUN_DIR="$DGB_REPO_ROOT/artifacts/runs/${RUN_ID}"
RUN_TIMINGS_PATH="${RUN_TIMINGS_PATH:-$RUN_DIR/timings.json}"
if [ -z "${TRAIN_METADATA_PATH:-}" ]; then
  if [ "$TRAINING_BACKEND" = "tinker" ]; then
    TRAIN_METADATA_PATH="$RUN_DIR/tinker_train_metadata.json"
  else
    TRAIN_METADATA_PATH="$RUN_DIR/training_metadata.json"
  fi
fi
CHAIN_START="$(date +%s)"
CHAIN_EXIT_CODE=0
mkdir -p "$RUN_DIR"

json_num() {
  local value="${1:-}"
  if [ -n "$value" ]; then printf '%s' "$value"; else printf 'null'; fi
}

json_str() {
  local value="${1:-}"
  if [ -z "$value" ]; then printf 'null'; return; fi
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  printf '"%s"' "$value"
}

write_timings() {
  local now
  now="$(date +%s)"
  cat > "$RUN_TIMINGS_PATH" <<EOF
{
  "run_id": "$RUN_ID",
  "chain_start": $(json_num "${CHAIN_START:-}"),
  "train_start": $(json_num "${TRAIN_START:-}"),
  "train_end": $(json_num "${TRAIN_END:-}"),
  "eval_start": $(json_num "${EVAL_START:-}"),
  "eval_end": $(json_num "${EVAL_END:-}"),
  "chain_end": $(json_num "${CHAIN_END:-$now}"),
  "exit_code": $(json_num "${CHAIN_EXIT_CODE:-}"),
  "train_metadata_path": $(json_str "$TRAIN_METADATA_PATH")
}
EOF
}

on_exit() {
  CHAIN_EXIT_CODE="$?"
  CHAIN_END="$(date +%s)"
  if [ -n "${EVAL_START:-}" ] && [ -z "${EVAL_END:-}" ]; then
    EVAL_END="$CHAIN_END"
  fi
  write_timings
}
trap on_exit EXIT

if [ ! -s "$TRAIN_DATA" ]; then
  echo "train data not found or empty: $TRAIN_DATA" >&2
  exit 1
fi

python3 "$DGB_REPO_ROOT/runner/lib/check_runtime_environment.py" \
  --training-backend "$TRAINING_BACKEND" \
  --require-keys

export RUN_TIMINGS_PATH TRAIN_METADATA_PATH MODEL

# 1) Train: provider LoRA SFT -> sampler checkpoint (writes TRAIN_METADATA_PATH).
TRAIN_START="$(date +%s)"
write_timings
bash "$DGB_PIPELINE_DIR/train.sh"
TRAIN_END="$(date +%s)"
write_timings

# 2) Eval: E2B sandboxes + selected backend + tool-call proxy sandbox.
#    No local Docker, no local proxy. The CLI writes the harbor result.json under
#    RUN_DIR/harbor/jobs and a backend-specific cost artifact,
#    which runner/lib/update_budget_state.py reads.
MODEL_PATH="$(python3 - "$TRAIN_METADATA_PATH" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
mp = data.get("model_path")
if not isinstance(mp, str) or not mp:
    raise SystemExit("model_path missing from train metadata")
print(mp)
PY
)"

eval "$(python3 - "$TRAIN_METADATA_PATH" <<'PY'
import json
import shlex
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for name, key in (
    ("METADATA_TRAINING_BACKEND", "training_backend"),
    ("TRAINING_SESSION_ID", "training_session_id"),
    ("TOKENIZER_MODEL", "tokenizer_model"),
    ("METADATA_TRAINING_BASE_URL", "training_base_url"),
):
    value = data.get(key)
    print(f"{name}={shlex.quote(value if isinstance(value, str) else '')}")
PY
)"
METADATA_TRAINING_BACKEND="${METADATA_TRAINING_BACKEND:-$TRAINING_BACKEND}"
FIREWORKS_SERVERLESS_BASE_URL="${METADATA_TRAINING_BASE_URL:-${FIREWORKS_SERVERLESS_BASE_URL:-https://api.fireworks.ai/training/v1/serverless}}"
if [ "$METADATA_TRAINING_BACKEND" = "fireworks" ]; then
  : "${TRAINING_SESSION_ID:?training_session_id missing from Fireworks training metadata}"
  : "${TOKENIZER_MODEL:?tokenizer_model missing from Fireworks training metadata}"
fi

eval_args=(
  --model-path "$MODEL_PATH"
  --run-dir "$RUN_DIR"
  --base-model "$MODEL"
  --training-backend "$METADATA_TRAINING_BACKEND"
  --harbor-dataset "$HARBOR_DATASET"
  --harbor-agent "$HARBOR_AGENT"
  --agent-config-profile "$HARBOR_AGENT_CONFIG_PROFILE"
  --n-tasks "$N_TASKS"
  --n-concurrent "$N_CONCURRENT"
  --n-attempts "$OFFICIAL_EVAL_N_ATTEMPTS"
  --step-limit "$OFFICIAL_EVAL_STEP_LIMIT"
)
if [ "$METADATA_TRAINING_BACKEND" = "fireworks" ]; then
  eval_args+=(
    --training-session-id "$TRAINING_SESSION_ID"
    --tokenizer-model "$TOKENIZER_MODEL"
    --fireworks-serverless-base-url "$FIREWORKS_SERVERLESS_BASE_URL"
  )
fi

EVAL_START="$(date +%s)"
write_timings
(
  cd "$DGB_REPO_ROOT"
  python3 -m backend.e2b_eval "${eval_args[@]}"
)
EVAL_END="$(date +%s)"
write_timings
