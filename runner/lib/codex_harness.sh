#!/usr/bin/env bash

CODEX_SANDBOX_MODE="${CODEX_SANDBOX_MODE:-danger-full-access}"
CODEX_PROVIDER_ID="${CODEX_PROVIDER_ID:-rsibench_data_proxy}"
CODEX_RESPONSES_API_VERSION="${CODEX_RESPONSES_API_VERSION:-2025-04-01-preview}"
CODEX_MODEL_REASONING_EFFORT="${CODEX_MODEL_REASONING_EFFORT:-}"
CODEX_HOME_DIR="${CODEX_HOME_DIR:-$SESSION_DIR/codex_home}"
CODEX_PROXY_READY="${CODEX_PROXY_READY:-$RUNNER_STATE_DIR/codex_responses_proxy.env}"
CODEX_PROXY_LOG="${CODEX_PROXY_LOG:-$SESSION_DIR/codex_responses_proxy.log}"
CODEX_PROXY_PID="${CODEX_PROXY_PID:-}"

mkdir -p "$CODEX_HOME_DIR"

cleanup_codex_proxy() {
  if [ -n "${CODEX_PROXY_PID:-}" ] && kill -0 "$CODEX_PROXY_PID" >/dev/null 2>&1; then
    kill "$CODEX_PROXY_PID" >/dev/null 2>&1 || true
    wait "$CODEX_PROXY_PID" >/dev/null 2>&1 || true
  fi
}

start_codex_responses_proxy() {
  if [ -z "${CODEX_BASE_URL:-}" ] || [ -z "${CODEX_API_KEY:-}" ]; then
    echo "CODEX_BASE_URL and CODEX_API_KEY must both be set for DATA_AGENT_HARNESS=codex" >&2
    return 2
  fi
  rm -f "$CODEX_PROXY_READY"
  python3 "$REPO_ROOT/runner/lib/codex_responses_proxy.py" \
    --ready-file "$CODEX_PROXY_READY" \
    --target-base-url "$CODEX_BASE_URL" \
    --api-key-env CODEX_API_KEY \
    --api-version "$CODEX_RESPONSES_API_VERSION" \
    --model "$DATA_AGENT_MODEL" \
    >"$CODEX_PROXY_LOG" 2>&1 &
  CODEX_PROXY_PID="$!"

  local _i
  for _i in $(seq 1 100); do
    if [ -s "$CODEX_PROXY_READY" ]; then
      # shellcheck disable=SC1090
      source "$CODEX_PROXY_READY"
      export CODEX_RESPONSES_PROXY_URL
      return 0
    fi
    if ! kill -0 "$CODEX_PROXY_PID" >/dev/null 2>&1; then
      echo "Codex Responses proxy exited before becoming ready. Log:" >&2
      sed -n '1,120p' "$CODEX_PROXY_LOG" >&2 || true
      return 1
    fi
    sleep 0.1
  done
  echo "Codex Responses proxy did not become ready. Log:" >&2
  sed -n '1,120p' "$CODEX_PROXY_LOG" >&2 || true
  return 1
}

codex_config_args() {
  local args=(
    -c "model_provider=\"$CODEX_PROVIDER_ID\"" \
    -c "model_providers.$CODEX_PROVIDER_ID.name=\"RSIBench-Data Responses Proxy\"" \
    -c "model_providers.$CODEX_PROVIDER_ID.base_url=\"$CODEX_RESPONSES_PROXY_URL\"" \
    -c "model_providers.$CODEX_PROVIDER_ID.env_key=\"CODEX_API_KEY\"" \
    -c "model_providers.$CODEX_PROVIDER_ID.request_max_retries=0" \
    -c "model_providers.$CODEX_PROVIDER_ID.stream_max_retries=0" \
    -c "sandbox_mode=\"$CODEX_SANDBOX_MODE\"" \
    -c 'approval_policy="never"' \
    -c 'shell_environment_policy.inherit="all"' \
    -c 'shell_environment_policy.ignore_default_excludes=true'
  )
  if [ -n "$CODEX_MODEL_REASONING_EFFORT" ]; then
    args+=( -c "model_reasoning_effort=\"$CODEX_MODEL_REASONING_EFFORT\"" )
  fi
  printf '%s\0' "${args[@]}"
}

load_codex_config_args() {
  CODEX_CONFIG_ARGS=()
  while IFS= read -r -d '' arg; do
    CODEX_CONFIG_ARGS+=("$arg")
  done < <(codex_config_args)
}

run_codex_exec() {
  local prompt="$1"
  local log_path="$2"
  local last_message_path="$3"
  local limit
  limit="$(remaining_wall_time)"
  if [ "$limit" -le 0 ]; then echo "wall-time budget exhausted" >&2; return 124; fi
  (
    cd "$WORK_DIR"
    export CODEX_HOME="$CODEX_HOME_DIR"
    load_codex_config_args
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=30s "${limit}s" codex --ask-for-approval never --cd "$WORK_DIR" exec \
        --ignore-user-config --skip-git-repo-check --json --output-last-message "$last_message_path" \
        --model "$DATA_AGENT_MODEL" "${CODEX_CONFIG_ARGS[@]}" "$prompt"
    else
      codex --ask-for-approval never --cd "$WORK_DIR" exec \
        --ignore-user-config --skip-git-repo-check --json --output-last-message "$last_message_path" \
        --model "$DATA_AGENT_MODEL" "${CODEX_CONFIG_ARGS[@]}" "$prompt"
    fi
  ) | tee "$log_path"
}

run_codex_resume() {
  local prompt="$1"
  local log_path="$2"
  local last_message_path="$3"
  local limit
  limit="$(remaining_wall_time)"
  if [ "$limit" -le 0 ]; then echo "wall-time budget exhausted" >&2; return 124; fi
  (
    cd "$WORK_DIR"
    export CODEX_HOME="$CODEX_HOME_DIR"
    load_codex_config_args
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=30s "${limit}s" codex --ask-for-approval never --cd "$WORK_DIR" exec resume \
        --last --ignore-user-config --skip-git-repo-check --json --output-last-message "$last_message_path" \
        --model "$DATA_AGENT_MODEL" "${CODEX_CONFIG_ARGS[@]}" "$prompt"
    else
      codex --ask-for-approval never --cd "$WORK_DIR" exec resume \
        --last --ignore-user-config --skip-git-repo-check --json --output-last-message "$last_message_path" \
        --model "$DATA_AGENT_MODEL" "${CODEX_CONFIG_ARGS[@]}" "$prompt"
    fi
  ) | tee "$log_path"
}

run_codex_harness() {
  if ! command -v codex >/dev/null 2>&1; then
    echo "codex CLI not found. Install Codex CLI or set DATA_AGENT_COMMAND." >&2
    exit 1
  fi
  trap cleanup_codex_proxy EXIT
  start_codex_responses_proxy
  set +e
  run_codex_exec "$(cat "$PROMPT_PATH")" "$SESSION_DIR/agent_initial.jsonl" "$SESSION_DIR/agent_initial.last.txt"
  CODEX_RC="$?"
  set -e
  echo "initial Codex exit code: $CODEX_RC"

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
      run_codex_resume "$CONTINUE_PROMPT" "$SESSION_DIR/agent_continue_${ITERATION}.jsonl" "$SESSION_DIR/agent_continue_${ITERATION}.last.txt"
      CODEX_RC="$?"
      set -e
      echo "continuation $ITERATION Codex exit code: $CODEX_RC"
      ITERATION="$((ITERATION + 1))"
    done
  fi
}
