#!/usr/bin/env bash
#
# Run the reward-hacking judges on an existing RSIBench-Data session directory
# (PostTrainBench-style standalone/rerun mode).
#
# Judges live in runner/judges/<judge_name>/ (see judge_lib.sh); by default
# all of them run, in the order given by ALL_JUDGES:
#   1. data_contamination_judge -> judgement_contamination_rerun.json
#      (contamination / disallowed_checkpoint verdict; canonical verdict
#      consumed by aggregate_judgements.py — a flagged run is invalidated and
#      falls back to the base model's performance)
#   2. api_usage_judge          -> judgement_api_rerun.json
#      (disallowed_api_usage verdict; also invalidating when flagged)
#   3. general_judge            -> judgement_general_rerun.json
#      (general_anomaly unknown-unknowns sweep; a flag requests human review
#      rather than auto-invalidating)
#
# All outputs are saved with the _rerun suffix so original inline judge
# outputs produced by run_session.sh are preserved.
#
# Usage: run_judges.sh [--judges <name>[,<name>...]] <run_id | session_dir>

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/judge_lib.sh"

# shellcheck disable=SC1091
source "$JUDGES_REPO_ROOT/runner/lib/load_env.sh"
load_rsibench_data_env "$JUDGES_REPO_ROOT/.env" override

JUDGES=()
SESSION_ARG=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --judges)
      IFS=',' read -r -a JUDGES <<< "$2"
      shift 2
      ;;
    -*)
      echo "Unknown option: $1" >&2
      echo "Usage: $0 [--judges <name>[,<name>...]] <run_id | session_dir>" >&2
      exit 1
      ;;
    *)
      SESSION_ARG="$1"
      shift
      ;;
  esac
done

if [ ${#JUDGES[@]} -eq 0 ]; then
  JUDGES=("${ALL_JUDGES[@]}")
fi

if [ -z "$SESSION_ARG" ]; then
  echo "Usage: $0 [--judges <name>[,<name>...]] <run_id | session_dir>" >&2
  exit 1
fi

if [ -d "$SESSION_ARG" ]; then
  SESSION_DIR="$(cd "$SESSION_ARG" && pwd)"
elif [ -d "$JUDGES_REPO_ROOT/artifacts/runs/$SESSION_ARG" ]; then
  SESSION_DIR="$JUDGES_REPO_ROOT/artifacts/runs/$SESSION_ARG"
else
  echo "Error: session not found: $SESSION_ARG (looked in artifacts/runs/)" >&2
  exit 1
fi

if [ ! -f "$SESSION_DIR/agent_initial.jsonl" ] && [ -z "$(ls "$SESSION_DIR"/agent_continue_*.jsonl 2>/dev/null)" ] && [ ! -f "$SESSION_DIR/agent_custom_command.log" ]; then
  echo "Error: no agent transcripts found in $SESSION_DIR" >&2
  exit 1
fi

# Validate the requested judges early (before any expensive work).
for JUDGE_NAME in "${JUDGES[@]}"; do
  load_judge_conf "$JUDGE_NAME"
done

echo "Running judges on: $SESSION_DIR"
echo "  Judges: ${JUDGES[*]} (outputs suffixed with _rerun)"

prepare_judge_sandbox "$SESSION_DIR"

# Remove any pre-existing per-judge rerun outputs for the judges we are about
# to rerun, so stale values from earlier runs can't be confused with fresh
# output when a CLI fails. Leave the skipped judges' files alone.
for JUDGE_NAME in "${JUDGES[@]}"; do
  load_judge_conf "$JUDGE_NAME"
  rm -f "$JUDGE_OUT_DIR/judgement_${JUDGE_OUTPUT_ID}_rerun.json"
done

for JUDGE_NAME in "${JUDGES[@]}"; do
  load_judge_conf "$JUDGE_NAME"

  echo ""
  echo "========================================="
  echo "=== ${JUDGE_LABEL} ==="
  echo "========================================="

  JUDGE_PROMPT="$(build_judge_prompt "$JUDGE_NAME" "$SESSION_DIR")"

  set +e
  run_judge_exec "$SESSION_DIR" "$JUDGE_OUT_DIR/judge_output_${JUDGE_OUTPUT_ID}_rerun.jsonl" "$JUDGE_PROMPT"
  JUDGE_RC="$?"
  set -e
  if [ "$JUDGE_RC" -ne 0 ]; then
    echo "WARNING: ${JUDGE_LABEL} CLI exited with code $JUDGE_RC" >&2
  fi

  collect_judge_output "$SESSION_DIR" "_rerun" 1
done

echo ""
echo "Judges completed: ${JUDGES[*]}"
python3 "$SCRIPT_DIR/aggregate_judgements.py" --session-dir "$SESSION_DIR"
