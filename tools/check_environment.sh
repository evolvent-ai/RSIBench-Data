#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$REPO_ROOT/runner/lib/load_env.sh"
load_rsibench_data_env "$REPO_ROOT/.env" override

echo "== Runtime environment =="
python3 "$REPO_ROOT/runner/lib/check_runtime_environment.py" --require-keys

echo "== Harbor =="
command -v harbor >/dev/null
harbor --help >/dev/null
echo "harbor ok"

echo "== Script syntax =="
bash -n \
  runner/run_session.sh \
  runner/lib/deepseek_harness.sh \
  runner/lib/kimi_code_harness.sh \
  runner/lib/codex_harness.sh \
  runner/run_official_eval.sh \
  runner/workspace_template/pipeline/run_chain.sh \
  runner/workspace_template/pipeline/train.sh \
  tools/setup_env.sh
python3 -m py_compile \
  backend/tinker/train_lora_sft.py \
  backend/tinker/estimate_attempt_cost.py \
  backend/tinker/pricing.py \
  backend/e2b_eval/e2b_eval.py \
  backend/e2b_eval/e2b_proxy_manager.py \
  backend/e2b_eval/proxy_template.py \
  backend/e2b_eval/tool_proxy.py \
  backend/e2b_eval/__main__.py \
  runner/lib/audit_agent_tamper.py \
  runner/lib/benchmark_spec.py \
  runner/lib/claude_usage_client.py \
  runner/lib/deepseek_harness_driver.py \
  runner/lib/check_runtime_environment.py \
  runner/lib/env_loader.py \
  runner/lib/validate_final_selection.py \
  runner/lib/validate_tinker_messages.py \
  runner/lib/validate_agent_run_config.py \
  runner/lib/update_budget_state.py \
  runner/lib/print_budget_status.py \
  runner/lib/summarize_data_agent_usage.py
echo "checks ok"
