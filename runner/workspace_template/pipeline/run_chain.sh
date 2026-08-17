#!/usr/bin/env bash
set -euo pipefail

: "${DGB_REPO_ROOT:?set by run_attempt.sh}"
: "${RUN_ID:?set by run_attempt.sh}"
: "${TRAIN_DATA:?set by run_attempt.sh}"
: "${MODEL:=Qwen/Qwen3.5-35B-A3B-Base}"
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
TRAIN_METADATA_PATH="${TRAIN_METADATA_PATH:-$RUN_DIR/tinker_train_metadata.json}"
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

python3 "$DGB_REPO_ROOT/runner/lib/check_runtime_environment.py" --require-keys

export RUN_TIMINGS_PATH TRAIN_METADATA_PATH MODEL

# 1) Train: Tinker LoRA SFT -> tinker:// sampler checkpoint (writes TRAIN_METADATA_PATH).
TRAIN_START="$(date +%s)"
write_timings
bash "$DGB_PIPELINE_DIR/train.sh"
TRAIN_END="$(date +%s)"
write_timings

# 2) Eval: E2B sandboxes + Tinker backend + tool-call proxy sandbox.
#    No local Docker, no local proxy. The CLI writes the harbor result.json under
#    RUN_DIR/harbor/jobs and the sampling cost to RUN_DIR/tinker_cost_estimate.json,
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

E2B_TIMEOUT_ARGS=()
if [ -n "${E2B_PROXY_TIMEOUT_SEC:-}" ]; then
  E2B_TIMEOUT_ARGS+=(--proxy-timeout-sec "$E2B_PROXY_TIMEOUT_SEC")
fi
if [ -n "${E2B_TASK_SANDBOX_TIMEOUT_SEC:-}" ]; then
  E2B_TIMEOUT_ARGS+=(--task-sandbox-timeout-sec "$E2B_TASK_SANDBOX_TIMEOUT_SEC")
fi

EVAL_START="$(date +%s)"
write_timings
(
  cd "$DGB_REPO_ROOT"
  python3 -m backend.e2b_eval \
    --model-path "$MODEL_PATH" \
    --run-dir "$RUN_DIR" \
    --base-model "$MODEL" \
    --harbor-dataset "$HARBOR_DATASET" \
    --harbor-agent "$HARBOR_AGENT" \
    --agent-config-profile "$HARBOR_AGENT_CONFIG_PROFILE" \
    --n-tasks "$N_TASKS" \
    --n-concurrent "$N_CONCURRENT" \
    --n-attempts "$OFFICIAL_EVAL_N_ATTEMPTS" \
    --step-limit "$OFFICIAL_EVAL_STEP_LIMIT" \
    "${E2B_TIMEOUT_ARGS[@]}"
)
EVAL_END="$(date +%s)"
write_timings
