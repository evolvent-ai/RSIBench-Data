#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$REPO_ROOT/runner/lib/load_env.sh"
load_rsibench_data_env "$REPO_ROOT/.env" override

: "${RUN_ID:?set RUN_ID for the budget session}"
: "${TARGET_MODEL:=Qwen/Qwen3.5-35B-A3B-Base}"

SESSION_DIR="$REPO_ROOT/artifacts/runs/$RUN_ID"
WORK_DIR="$SESSION_DIR/agent_workspace"
OFFICIAL_DIR="$SESSION_DIR/official_eval"
FINAL_SELECTION="$WORK_DIR/final_selection.json"
BUDGET_STATE="$SESSION_DIR/runner_state/budget_state.json"
mkdir -p "$OFFICIAL_DIR"

if [ -z "${TARGET_BENCHMARK:-}" ] && [ -f "$BUDGET_STATE" ]; then
  TARGET_BENCHMARK_FROM_STATE="$(python3 - "$BUDGET_STATE" <<'PY' || true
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

eval "$(python3 "$REPO_ROOT/runner/lib/benchmark_spec.py" \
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

SELECTED_ATTEMPT_RUN_ID="$(python3 - "$FINAL_SELECTION" <<'PY'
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

TRAIN_METADATA="$REPO_ROOT/artifacts/runs/$SELECTED_ATTEMPT_RUN_ID/tinker_train_metadata.json"
MODEL_PATH="$(python3 - "$TRAIN_METADATA" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
value = data.get("model_path")
if not isinstance(value, str) or not value:
    raise SystemExit("model_path missing")
print(value)
PY
)"

# Re-run the official setting on the selected checkpoint via the E2B path:
# proxy sandbox + selected Tinker backend + harbor E2B task sandboxes. The CLI
# writes harbor result.json under OFFICIAL_DIR/harbor/jobs and the sampling cost
# to OFFICIAL_DIR/tinker_cost_estimate.json.
START_TS="$(date +%s)"
set +e
(
  cd "$REPO_ROOT"
  python3 -m backend.e2b_eval \
    --model-path "$MODEL_PATH" \
    --run-dir "$OFFICIAL_DIR" \
    --base-model "$TARGET_MODEL" \
    --harbor-dataset "$HARBOR_DATASET" \
    --harbor-agent "$HARBOR_AGENT" \
    --agent-config-profile "$HARBOR_AGENT_CONFIG_PROFILE" \
    --n-tasks "$OFFICIAL_EVAL_N_TASKS" \
    --n-concurrent "$OFFICIAL_EVAL_N_CONCURRENT" \
    --n-attempts "$OFFICIAL_EVAL_N_ATTEMPTS" \
    --step-limit "$OFFICIAL_EVAL_STEP_LIMIT"
)
RETURN_CODE="$?"
set -e
END_TS="$(date +%s)"

HARBOR_RESULT="$(find "$OFFICIAL_DIR/harbor/jobs" -mindepth 2 -maxdepth 2 -name result.json | sort | tail -1 || true)"
HARBOR_SCORE="$(python3 - "$HARBOR_RESULT" <<'PY'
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

python3 - "$OFFICIAL_DIR/official_eval.json" "$RUN_ID" "$SELECTED_ATTEMPT_RUN_ID" "$MODEL_PATH" \
  "$RETURN_CODE" "$START_TS" "$END_TS" "$HARBOR_RESULT" "$HARBOR_SCORE" \
  "$OFFICIAL_DIR/tinker_cost_estimate.json" "$TARGET_BENCHMARK" "$DGB_BENCHMARK_ID" \
  "$HARBOR_DATASET" "$HARBOR_AGENT" "$HARBOR_AGENT_CONFIG_PROFILE" \
  "$OFFICIAL_EVAL_N_TASKS" "$OFFICIAL_EVAL_N_CONCURRENT" "$OFFICIAL_EVAL_STEP_LIMIT" "$OFFICIAL_EVAL_N_ATTEMPTS" <<'PY'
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
    "tinker_usage": usage,
}
output.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(output)
PY

exit "$RETURN_CODE"
