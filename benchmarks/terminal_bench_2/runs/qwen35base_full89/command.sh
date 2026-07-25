#!/usr/bin/env bash
set -euo pipefail
cd /mnt/data/RSIBench-Data
set -a
source .env
set +a
.venv/bin/python -m backend.e2b_eval \
  --model-path 'Qwen/Qwen3.5-35B-A3B-Base' \
  --base-model 'Qwen/Qwen3.5-35B-A3B-Base' \
  --run-dir 'benchmarks/terminal_bench_2/runs/qwen35base_full89' \
  --harbor-dataset 'terminal-bench/terminal-bench-2' \
  --harbor-agent 'terminus-2' \
  --agent-config-profile 'terminus_2' \
  --n-tasks 89 \
  --n-concurrent 32 \
  --step-limit 200
