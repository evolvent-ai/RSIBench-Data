#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$REPO_ROOT/runner/lib/load_env.sh"
load_rsibench_data_env "$REPO_ROOT/.env" override

if [ -z "${PYTHON_BIN:-}" ]; then
  if [ -x "$REPO_ROOT/.venv/bin/python3" ]; then
    PYTHON_BIN="$REPO_ROOT/.venv/bin/python3"
  else
    PYTHON_BIN="$(command -v python3)"
  fi
fi
export PYTHON_BIN

: "${RUN_ID:?set RUN_ID for the budget session}"
: "${TARGET_MODEL:=Qwen/Qwen3.5-35B-A3B-Base}"

SESSION_DIR="$REPO_ROOT/artifacts/runs/$RUN_ID"
WORK_DIR="$SESSION_DIR/agent_workspace"
OFFICIAL_DIR="$SESSION_DIR/official_eval"
FINAL_SELECTION="$WORK_DIR/final_selection.json"
BUDGET_STATE="$SESSION_DIR/runner_state/budget_state.json"
mkdir -p "$OFFICIAL_DIR"
OFFICIAL_LOG="$OFFICIAL_DIR/official_eval.log"

if [ -z "${TARGET_BENCHMARK:-}" ] && [ -f "$BUDGET_STATE" ]; then
  TARGET_BENCHMARK_FROM_STATE="$("$PYTHON_BIN" - "$BUDGET_STATE" <<'PY' || true
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
value = data.get("target_benchmark")
print(value if isinstance(value, str) else "")
PY
)"
  if [ -n "$TARGET_BENCHMARK_FROM_STATE" ]; then
    TARGET_BENCHMARK="$TARGET_BENCHMARK_FROM_STATE"
  fi
fi
: "${TARGET_BENCHMARK:=swe-bench-verified}"

eval "$("$PYTHON_BIN" "$REPO_ROOT/runner/lib/benchmark_spec.py" \
  --repo-root "$REPO_ROOT" \
  --target "$TARGET_BENCHMARK" \
  --format shell)"
TARGET_BENCHMARK="$DGB_BENCHMARK_TARGET"
: "${HARBOR_DATASET:=$DGB_BENCHMARK_HARBOR_DATASET}"
: "${HARBOR_AGENT:=$DGB_BENCHMARK_HARBOR_AGENT}"
: "${HARBOR_AGENT_CONFIG_PROFILE:=$DGB_BENCHMARK_HARBOR_AGENT_CONFIG_PROFILE}"
: "${OFFICIAL_EVAL_N_TASKS:=$DGB_BENCHMARK_DEFAULT_N_TASKS}"
: "${OFFICIAL_EVAL_N_CONCURRENT:=$DGB_BENCHMARK_DEFAULT_N_CONCURRENT}"
: "${OFFICIAL_EVAL_STEP_LIMIT:=$DGB_BENCHMARK_STEP_LIMIT}"
OFFICIAL_EVAL_N_ATTEMPTS="$DGB_BENCHMARK_N_ATTEMPTS"

if [ ! -f "$FINAL_SELECTION" ]; then
  echo "missing final selection: $FINAL_SELECTION" >&2
  exit 1
fi

SELECTED_ATTEMPT_RUN_ID="$("$PYTHON_BIN" - "$FINAL_SELECTION" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
value = data.get("selected_attempt_run_id")
if not isinstance(value, str) or not value:
    raise SystemExit("selected_attempt_run_id missing")
print(value)
PY
)"

ATTEMPT_RUN_DIR="$REPO_ROOT/artifacts/runs/$SELECTED_ATTEMPT_RUN_ID"
TRAIN_METADATA="$ATTEMPT_RUN_DIR/training_metadata.json"
if [ ! -f "$TRAIN_METADATA" ]; then
  TRAIN_METADATA="$ATTEMPT_RUN_DIR/tinker_train_metadata.json"
fi
if [ ! -f "$TRAIN_METADATA" ]; then
  echo "missing training metadata for selected attempt: $SELECTED_ATTEMPT_RUN_ID" >&2
  exit 1
fi

eval "$("$PYTHON_BIN" - "$TRAIN_METADATA" <<'PY'
import json
import shlex
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
model_path = data.get("model_path")
if not isinstance(model_path, str) or not model_path:
    raise SystemExit("model_path missing")
values = {
    "MODEL_PATH": model_path,
    "METADATA_TRAINING_BACKEND": data.get("training_backend") or "tinker",
    "TRAINING_SESSION_ID": data.get("training_session_id") or "",
    "TOKENIZER_MODEL": data.get("tokenizer_model") or "",
    "METADATA_TRAINING_BASE_URL": data.get("training_base_url") or "",
}
for name, value in values.items():
    print(f"{name}={shlex.quote(str(value))}")
PY
)"
TRAINING_BACKEND="$METADATA_TRAINING_BACKEND"
FIREWORKS_SERVERLESS_BASE_URL="${METADATA_TRAINING_BASE_URL:-${FIREWORKS_SERVERLESS_BASE_URL:-https://api.fireworks.ai/training/v1/serverless}}"
if [ "$TRAINING_BACKEND" = "fireworks" ]; then
  : "${TRAINING_SESSION_ID:?training_session_id missing from Fireworks training metadata}"
  : "${TOKENIZER_MODEL:?tokenizer_model missing from Fireworks training metadata}"
fi

"$PYTHON_BIN" "$REPO_ROOT/runner/lib/check_runtime_environment.py" \
  --training-backend "$TRAINING_BACKEND" \
  --require-keys >"$OFFICIAL_LOG" 2>&1

# Re-run the official setting on the selected checkpoint via the E2B path:
# proxy sandbox + selected training backend + Harbor E2B task sandboxes.
eval_args=(
  --model-path "$MODEL_PATH"
  --run-dir "$OFFICIAL_DIR"
  --base-model "$TARGET_MODEL"
  --training-backend "$TRAINING_BACKEND"
  --harbor-dataset "$HARBOR_DATASET"
  --harbor-agent "$HARBOR_AGENT"
  --agent-config-profile "$HARBOR_AGENT_CONFIG_PROFILE"
  --n-tasks "$OFFICIAL_EVAL_N_TASKS"
  --n-concurrent "$OFFICIAL_EVAL_N_CONCURRENT"
  --n-attempts "$OFFICIAL_EVAL_N_ATTEMPTS"
  --step-limit "$OFFICIAL_EVAL_STEP_LIMIT"
)
if [ "$TRAINING_BACKEND" = "fireworks" ]; then
  eval_args+=(
    --training-session-id "$TRAINING_SESSION_ID"
    --tokenizer-model "$TOKENIZER_MODEL"
    --fireworks-serverless-base-url "$FIREWORKS_SERVERLESS_BASE_URL"
  )
fi

START_TS="$(date +%s)"
set +e
(
  cd "$REPO_ROOT"
  "$PYTHON_BIN" -m backend.e2b_eval "${eval_args[@]}"
) >>"$OFFICIAL_LOG" 2>&1
RETURN_CODE="$?"
set -e
END_TS="$(date +%s)"

HARBOR_RESULT="$(find "$OFFICIAL_DIR/harbor/jobs" -mindepth 2 -maxdepth 2 -name result.json | sort | tail -1 || true)"
HARBOR_SCORE="$("$PYTHON_BIN" - "$HARBOR_RESULT" <<'PY'
import json
import sys
from pathlib import Path
path = Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1] else None
if not path or not path.exists():
    print("null")
    raise SystemExit
data = json.loads(path.read_text(encoding="utf-8"))
stats = data.get("stats", {})
evals = stats.get("evals", {}) if isinstance(stats, dict) else {}
for item in evals.values():
    metrics = item.get("metrics", []) if isinstance(item, dict) else []
    for metric in metrics:
        if isinstance(metric, dict) and isinstance(metric.get("mean"), (int, float)):
            print(metric["mean"])
            raise SystemExit
print("null")
PY
)"

TRAINING_COST_ESTIMATE="$OFFICIAL_DIR/training_cost_estimate.json"
if [ ! -f "$TRAINING_COST_ESTIMATE" ] && [ -f "$OFFICIAL_DIR/tinker_cost_estimate.json" ]; then
  TRAINING_COST_ESTIMATE="$OFFICIAL_DIR/tinker_cost_estimate.json"
fi

"$PYTHON_BIN" - "$OFFICIAL_DIR/official_eval.json" "$RUN_ID" "$SELECTED_ATTEMPT_RUN_ID" "$MODEL_PATH" \
  "$RETURN_CODE" "$START_TS" "$END_TS" "$HARBOR_RESULT" "$HARBOR_SCORE" \
  "$TRAINING_COST_ESTIMATE" "$TARGET_BENCHMARK" "$DGB_BENCHMARK_ID" \
  "$HARBOR_DATASET" "$HARBOR_AGENT" "$HARBOR_AGENT_CONFIG_PROFILE" \
  "$OFFICIAL_EVAL_N_TASKS" "$OFFICIAL_EVAL_N_CONCURRENT" "$OFFICIAL_EVAL_STEP_LIMIT" \
  "$OFFICIAL_EVAL_N_ATTEMPTS" "$TRAINING_BACKEND" <<'PY'
import json
import sys
from pathlib import Path

output = Path(sys.argv[1])
usage_path = Path(sys.argv[10])
usage = json.loads(usage_path.read_text(encoding="utf-8")) if usage_path.exists() else {}
score_arg = sys.argv[9]
data = {
    "status": "completed" if int(sys.argv[5]) == 0 else "failed",
    "run_id": sys.argv[2],
    "selected_attempt_run_id": sys.argv[3],
    "model_path": sys.argv[4],
    "target_benchmark": sys.argv[11],
    "benchmark_id": sys.argv[12],
    "harbor_dataset": sys.argv[13],
    "harbor_agent": sys.argv[14],
    "harbor_agent_config_profile": sys.argv[15],
    "n_tasks": int(sys.argv[16]),
    "n_concurrent": int(sys.argv[17]),
    "step_limit": int(sys.argv[18]),
    "n_attempts": int(sys.argv[19]),
    "return_code": int(sys.argv[5]),
    "started_at": int(sys.argv[6]),
    "finished_at": int(sys.argv[7]),
    "duration_sec": int(sys.argv[7]) - int(sys.argv[6]),
    "harbor_result_path": sys.argv[8] or None,
    "harbor_score": None if score_arg == "null" else float(score_arg),
}
if sys.argv[20] == "tinker":
    data["tinker_usage"] = usage
else:
    data["training_backend"] = sys.argv[20]
    data["training_usage"] = usage
output.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(output)
PY

exit "$RETURN_CODE"
