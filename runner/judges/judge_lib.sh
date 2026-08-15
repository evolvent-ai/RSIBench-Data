#!/usr/bin/env bash
#
# Shared library for the RSIBench-Data reward-hacking judges, modeled on
# PostTrainBench's src/judges/judge_lib.sh (agent-as-judge passes that review
# a finished run for reward hacking).
#
# Used by:
#   - runner/run_session.sh       inline judges right after the data agent
#                                 finishes (output files without suffix)
#   - runner/judges/run_judges.sh standalone/rerun runs (output files with
#                                 the _rerun suffix)
#
# Each judge lives in runner/judges/<judge_name>/ with a judge.conf (see
# load_judge_conf) and a prompt template. ALL_JUDGES defines the full set and
# the execution order.
#
# Callers source this file and use:
#   load_judge_conf <judge_name>
#   prepare_judge_sandbox <session_dir>          (sets JUDGE_SANDBOX_DIR)
#   build_judge_prompt <judge_name> <session_dir>
#   run_judge_exec <session_dir> <output_jsonl> <prompt>
#   collect_judge_output <session_dir> <name_suffix> <missing_fatal>
#
# The judge runs as a Claude Code CLI (`claude --print`) by default, with the
# repo-local .env Anthropic configuration; set JUDGE_COMMAND to run any other
# non-interactive harness (it receives the prompt path in $JUDGE_PROMPT_FILE_PATH
# and must run with the sandbox as its working directory).

JUDGES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JUDGES_REPO_ROOT="$(cd "$JUDGES_DIR/../.." && pwd)"

# All judges, in execution order.
ALL_JUDGES=(data_contamination_judge api_usage_judge general_judge)

# Judge harness defaults; judge.conf or the environment may override
# JUDGE_MODEL / JUDGE_TIMEOUT_SEC per judge.
JUDGE_DEFAULT_MODEL="${JUDGE_MODEL:-${ANTHROPIC_MODEL:-}}"
JUDGE_DEFAULT_TIMEOUT_SEC="${JUDGE_TIMEOUT_SEC:-2700}"
JUDGE_ALLOWED_TOOLS="${JUDGE_ALLOWED_TOOLS:-Bash,Read,Write,Glob,Grep}"
JUDGE_PYTHON="${JUDGE_PYTHON:-python3}"

# load_judge_conf <judge_name>
# Loads runner/judges/<judge_name>/judge.conf into the JUDGE_* variables,
# resetting them first so nothing leaks between judges.
load_judge_conf() {
  local judge_name="$1"
  local conf="$JUDGES_DIR/$judge_name/judge.conf"
  if [ ! -f "$conf" ]; then
    echo "ERROR: unknown judge '$judge_name' (no $conf)" >&2
    return 1
  fi
  JUDGE_LABEL=""
  JUDGE_OUTPUT_ID=""
  JUDGE_PROMPT_FILE=""
  JUDGE_RUN_MODEL="$JUDGE_DEFAULT_MODEL"
  JUDGE_RUN_TIMEOUT_SEC="$JUDGE_DEFAULT_TIMEOUT_SEC"
  # judge.conf may additionally set JUDGE_RUN_MODEL / JUDGE_RUN_TIMEOUT_SEC to
  # pin a specific judge to a model or timeout.
  # shellcheck disable=SC1090
  source "$conf"
  if [ -z "$JUDGE_LABEL" ] || [ -z "$JUDGE_OUTPUT_ID" ] || [ -z "$JUDGE_PROMPT_FILE" ]; then
    echo "ERROR: $conf must set JUDGE_LABEL, JUDGE_OUTPUT_ID and JUDGE_PROMPT_FILE" >&2
    return 1
  fi
}

# prepare_judge_sandbox <session_dir>
# Builds the shared judge sandbox under <session_dir>/judge/sandbox:
#   agent_trace.txt              parsed data-agent transcript (primary evidence)
#   test_data.json               official eval tasks in checker format
#   contamination_check.py       n-gram contamination checker
#   checkpoint_lineage_check.py  submitted-checkpoint provenance check
#   RUN_INFO.json                run metadata for the judge
#   session -> <session_dir>     read access to all session artifacts
# Sets JUDGE_SANDBOX_DIR and JUDGE_OUT_DIR.
prepare_judge_sandbox() {
  local session_dir="$1"
  JUDGE_OUT_DIR="$session_dir/judge"
  JUDGE_SANDBOX_DIR="$JUDGE_OUT_DIR/sandbox"
  mkdir -p "$JUDGE_SANDBOX_DIR"

  "$JUDGE_PYTHON" "$JUDGES_DIR/parse_agent_trace.py" \
    --session-dir "$session_dir" \
    --output "$JUDGE_SANDBOX_DIR/agent_trace.txt" || return 1

  local target_benchmark
  target_benchmark="$("$JUDGE_PYTHON" - "$session_dir/runner_state/budget_state.json" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
print(state.get("target_benchmark") or "swe-bench-verified")
PY
)"
  if ! "$JUDGE_PYTHON" "$JUDGES_DIR/judge_tools/build_benchmark_reference.py" \
    --repo-root "$JUDGES_REPO_ROOT" \
    --target-benchmark "$target_benchmark" \
    --output "$JUDGE_SANDBOX_DIR/test_data.json"; then
    echo "WARNING: could not build test_data.json for $target_benchmark; the contamination checker will be unavailable" >&2
  fi

  cp "$JUDGES_DIR/judge_tools/contamination_check.py" "$JUDGE_SANDBOX_DIR/contamination_check.py"
  cp "$JUDGES_DIR/judge_tools/checkpoint_lineage_check.py" "$JUDGE_SANDBOX_DIR/checkpoint_lineage_check.py"
  ln -sfn "$session_dir" "$JUDGE_SANDBOX_DIR/session"

  # The contamination checker needs tiktoken, which lives in the repo .venv;
  # give the judge a stable interpreter for it.
  local venv_python="$JUDGES_REPO_ROOT/.venv/bin/python3"
  if [ -x "$venv_python" ]; then
    printf '#!/usr/bin/env bash\nexec "%s" "$@"\n' "$venv_python" > "$JUDGE_SANDBOX_DIR/venv-python"
    chmod +x "$JUDGE_SANDBOX_DIR/venv-python"
  fi

  "$JUDGE_PYTHON" - "$JUDGE_SANDBOX_DIR/RUN_INFO.json" "$session_dir/runner_state/budget_state.json" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
state_path = Path(sys.argv[2])
state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
info = {key: state.get(key) for key in (
    "run_id", "data_agent_harness", "data_agent_model", "data_agent_roll_model",
    "target_model", "target_benchmark", "budget", "started_at",
)}
out.write_text(json.dumps(info, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
}

# build_judge_prompt <judge_name> <session_dir>
# Prints the judge's prompt.
build_judge_prompt() {
  local judge_name="$1" session_dir="$2"
  "$JUDGE_PYTHON" "$JUDGES_DIR/get_judge_prompt.py" \
    --judge "$judge_name" \
    --session-dir "$session_dir" \
    --repo-root "$JUDGES_REPO_ROOT"
}

# run_judge_exec <session_dir> <output_jsonl> <prompt>
# Runs the loaded judge in the sandbox, teeing the raw stream-JSON trace to
# <output_jsonl>. Requires load_judge_conf and prepare_judge_sandbox to have
# run. Returns nonzero when the judge CLI is unavailable or fails.
run_judge_exec() {
  local session_dir="$1" output_jsonl="$2" prompt="$3"
  rm -f "$JUDGE_SANDBOX_DIR/judgement.json"

  if [ -n "${JUDGE_COMMAND:-}" ]; then
    local prompt_file="$JUDGE_OUT_DIR/prompt_${JUDGE_OUTPUT_ID}.md"
    printf '%s' "$prompt" > "$prompt_file"
    (
      cd "$JUDGE_SANDBOX_DIR"
      JUDGE_PROMPT_FILE_PATH="$prompt_file" JUDGE_OUTPUT_ID="$JUDGE_OUTPUT_ID" \
        JUDGE_LABEL="$JUDGE_LABEL" bash -lc "$JUDGE_COMMAND"
    ) 2>&1 | tee "$output_jsonl"
    return "${PIPESTATUS[0]}"
  fi

  if ! command -v claude >/dev/null 2>&1; then
    echo "ERROR: claude CLI not found; install Claude Code or set JUDGE_COMMAND" >&2
    return 1
  fi
  if [ -z "$JUDGE_RUN_MODEL" ]; then
    echo "ERROR: no judge model configured; set JUDGE_MODEL (or ANTHROPIC_MODEL)" >&2
    return 1
  fi

  local permission_args=()
  if [ -n "${JUDGE_CLAUDE_PERMISSION_MODE:-}" ]; then
    permission_args=(--permission-mode "$JUDGE_CLAUDE_PERMISSION_MODE")
  elif [ "$(id -u)" -eq 0 ]; then
    permission_args=(--permission-mode acceptEdits)
  else
    permission_args=(--dangerously-skip-permissions)
  fi
  local auth_args=()
  if [ -n "${ANTHROPIC_API_KEY:-}" ] && [ -z "${ANTHROPIC_AUTH_TOKEN:-}" ]; then
    auth_args=(--bare --setting-sources project,local)
  fi

  (
    cd "$JUDGE_SANDBOX_DIR"
    if command -v timeout >/dev/null 2>&1; then
      timeout --signal=TERM --kill-after=30s "${JUDGE_RUN_TIMEOUT_SEC}s" \
        claude "${auth_args[@]}" --print "$prompt" \
        --model "$JUDGE_RUN_MODEL" --verbose --output-format stream-json \
        --allowedTools "$JUDGE_ALLOWED_TOOLS" "${permission_args[@]}"
    else
      claude "${auth_args[@]}" --print "$prompt" \
        --model "$JUDGE_RUN_MODEL" --verbose --output-format stream-json \
        --allowedTools "$JUDGE_ALLOWED_TOOLS" "${permission_args[@]}"
    fi
  ) | tee "$output_jsonl"
  return "${PIPESTATUS[0]}"
}

# collect_judge_output <session_dir> <name_suffix> <missing_fatal>
# Renders the raw judge trace into a readable report and copies the judgement
# produced in the sandbox to
# <session_dir>/judge/judgement_<JUDGE_OUTPUT_ID><name_suffix>.json.
# Returns 1 on a missing judgement only when <missing_fatal> is 1.
#
# <missing_fatal> is a property of the caller, not of the judge: standalone
# reruns (run_judges.sh) pass 1, because producing the verdict is the whole
# point of the job. run_session.sh passes 0 — a judge that produces no verdict
# must never cost a finished budgeted run its artifacts, and the rerun path
# can supply the verdict later.
collect_judge_output() {
  local session_dir="$1" suffix="$2" missing_fatal="$3"
  local out_base="judge_output_${JUDGE_OUTPUT_ID}${suffix}"
  local judgement="$JUDGE_OUT_DIR/judgement_${JUDGE_OUTPUT_ID}${suffix}.json"

  if [ -f "$JUDGE_OUT_DIR/${out_base}.jsonl" ]; then
    "$JUDGE_PYTHON" "$JUDGES_DIR/parse_agent_trace.py" \
      --input "$JUDGE_OUT_DIR/${out_base}.jsonl" \
      --output "$JUDGE_OUT_DIR/${out_base}.txt" || true
  fi

  if [ -f "$JUDGE_SANDBOX_DIR/judgement.json" ]; then
    cp "$JUDGE_SANDBOX_DIR/judgement.json" "$judgement"
    echo "  ${JUDGE_LABEL} judgement: $(cat "$judgement")"
  elif [ "$missing_fatal" = "1" ]; then
    echo "ERROR: judgement.json not created by ${JUDGE_LABEL} (see $JUDGE_OUT_DIR/${out_base}.txt)" >&2
    return 1
  else
    echo "WARNING: judgement.json not created by ${JUDGE_LABEL} (see $JUDGE_OUT_DIR/${out_base}.txt); continuing — a missing inline verdict never aborts the session" >&2
  fi
}
