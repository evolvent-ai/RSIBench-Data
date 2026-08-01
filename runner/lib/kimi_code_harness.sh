#!/usr/bin/env bash

KIMI_CODE_HOME_DIR="${KIMI_CODE_HOME_DIR:-$SESSION_DIR/kimi_code_home}"
KIMI_CODE_PERMISSION_MODE="${KIMI_CODE_PERMISSION_MODE:-yolo}"
KIMI_CODE_MODEL_ALIAS="__kimi_env_model__"

configure_kimi_code_env() {
  if [ -z "${KIMI_MODEL_API_KEY:-}" ]; then
    echo "KIMI_MODEL_API_KEY must be set for DATA_AGENT_HARNESS=kimi-code" >&2
    return 2
  fi

  mkdir -p "$KIMI_CODE_HOME_DIR"
  cat > "$KIMI_CODE_HOME_DIR/config.toml" <<EOF_CONFIG
# Session-local RSIBench-Data Kimi Code config.
default_permission_mode = "$KIMI_CODE_PERMISSION_MODE"
EOF_CONFIG

  export KIMI_CODE_HOME="$KIMI_CODE_HOME_DIR"
  export KIMI_MODEL_NAME="$DATA_AGENT_MODEL"
}

run_kimi_prompt() {
  local prompt="$1"
  local log_path="$2"
  local limit
  limit="$(remaining_wall_time)"
  if [ "$limit" -le 0 ]; then echo "wall-time budget exhausted" >&2; return 124; fi
  (
    cd "$WORK_DIR"
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=30s "${limit}s" kimi -p "$prompt" \
        --model "$KIMI_CODE_MODEL_ALIAS" --output-format stream-json ${KIMI_CODE_ARGS:-}
    else
      kimi -p "$prompt" --model "$KIMI_CODE_MODEL_ALIAS" --output-format stream-json ${KIMI_CODE_ARGS:-}
    fi
  ) | tee "$log_path"
}

run_kimi_continue() {
  local prompt="$1"
  local log_path="$2"
  local limit
  limit="$(remaining_wall_time)"
  if [ "$limit" -le 0 ]; then echo "wall-time budget exhausted" >&2; return 124; fi
  (
    cd "$WORK_DIR"
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=30s "${limit}s" kimi --continue -p "$prompt" \
        --model "$KIMI_CODE_MODEL_ALIAS" --output-format stream-json ${KIMI_CODE_ARGS:-}
    else
      kimi --continue -p "$prompt" --model "$KIMI_CODE_MODEL_ALIAS" --output-format stream-json ${KIMI_CODE_ARGS:-}
    fi
  ) | tee "$log_path"
}

run_kimi_code_harness() {
  if ! command -v kimi >/dev/null 2>&1; then
    echo "kimi CLI not found. Install Kimi Code or set DATA_AGENT_COMMAND." >&2
    exit 1
  fi
  configure_kimi_code_env

  set +e
  run_kimi_prompt "$(cat "$PROMPT_PATH")" "$SESSION_DIR/agent_initial.jsonl"
  KIMI_RC="$?"
  set -e
  echo "initial Kimi Code exit code: $KIMI_RC"

  if [ "$DATA_AGENT_REPROMPT" = "1" ]; then
    ITERATION=1
    while [ ! -f "$WORK_DIR/final_selection.json" ]; do
      REMAINING_WALL="$(remaining_wall_time)"
      REMAINING_COST="$(remaining_cost)"
      if [ "$REMAINING_WALL" -le "$MIN_REMAINING_SEC" ]; then break; fi
      python3 - "$REMAINING_COST" <<'PY' || break
import sys
raise SystemExit(0 if float(sys.argv[1]) > 0 else 1)
PY
      STATUS="$(bash "$WORK_DIR/budget_status.sh" 2>&1 || true)"
      CONTINUE_PROMPT="Continue the same RSIBench-Data Tinker run. You have not submitted a final attempt yet. Current budget status:\n\n$STATUS\n\nDo not background run_attempt.sh with nohup, &, disown, setsid, watcher scripts, or task/waiter mechanisms. Run at most one attempt at a time in the foreground as bash run_attempt.sh <attempt_id>, keep the command active until it returns, then inspect budget_status.sh and artifacts. If an attempt is already running, wait for it to finish instead of launching a duplicate. If a completed best attempt exists and remaining wall time is under one hour, immediately run bash final_submit.sh <best_attempt_id>. In the final two hours, do not launch a heavier or speculative attempt over a completed best; only run a new attempt if the measured ETA plus a 30-minute submit buffer fits. Finish by running bash final_submit.sh <attempt_id> before budget is exhausted."
      set +e
      run_kimi_continue "$CONTINUE_PROMPT" "$SESSION_DIR/agent_continue_${ITERATION}.jsonl"
      KIMI_RC="$?"
      set -e
      echo "continuation $ITERATION Kimi Code exit code: $KIMI_RC"
      ITERATION="$((ITERATION + 1))"
    done
  fi
}
