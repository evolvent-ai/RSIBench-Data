#!/usr/bin/env bash

DEEPSEEK_SESSION_ROOT="$SESSION_DIR/deepseek_sessions"
DEEPSEEK_HOME_DIR="$RUNNER_STATE_DIR/deepseek_home"
DEEPSEEK_SESSION_ID="data-agent"

run_deepseek_driver() {
  local limit
  local args=(
    python3 "$REPO_ROOT/runner/lib/deepseek_harness_driver.py"
    --workspace "$WORK_DIR"
    --session-dir "$SESSION_DIR"
    --session-root "$DEEPSEEK_SESSION_ROOT"
    --dsh-home "$DEEPSEEK_HOME_DIR"
    --cordis "$REPO_ROOT/runner/lib/deepseek_harness.cordis.yml"
    --session-id "$DEEPSEEK_SESSION_ID"
    --model "$DATA_AGENT_MODEL"
    --prompt-path "$PROMPT_PATH"
    --budget-state "$BUDGET_STATE"
    --budget-status-script "$WORK_DIR/budget_status.sh"
    --final-selection "$WORK_DIR/final_selection.json"
    --wall-time-budget-sec "$WALL_TIME_BUDGET_SEC"
    --min-remaining-sec "$MIN_REMAINING_SEC"
    --reprompt "$DATA_AGENT_REPROMPT"
  )

  limit="$(remaining_wall_time)"
  if [ "$limit" -le 0 ]; then
    echo "wall-time budget exhausted" >&2
    return 124
  fi
  (
    cd "$WORK_DIR"
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=30s "${limit}s" "${args[@]}"
    else
      "${args[@]}"
    fi
  )
}

run_deepseek_harness() {
  if ! python3 -c 'import deepseek_harness' >/dev/null 2>&1; then
    echo "deepseek-harness-sdk not found. Run bash tools/setup_env.sh and activate .venv." >&2
    return 1
  fi
  mkdir -p "$DEEPSEEK_SESSION_ROOT" "$DEEPSEEK_HOME_DIR"

  set +e
  run_deepseek_driver
  DEEPSEEK_RC="$?"
  set -e
  echo "DeepSeek Harness exit code: $DEEPSEEK_RC"
  DATA_AGENT_COMMAND_RC="$DEEPSEEK_RC"
}
