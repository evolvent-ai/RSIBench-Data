#!/usr/bin/env bash
set -eo pipefail
cd /mnt/data/metabot-workspace-codex/RSIBench-Data
source runner/lib/load_env.sh
load_rsibench_data_env .env override
.venv/bin/python -m backend.e2b_eval \
  --model-path 'Qwen/Qwen3.5-35B-A3B-Base' \
  --base-model 'Qwen/Qwen3.5-35B-A3B-Base' \
  --run-dir 'benchmarks/swe_bench_verified/runs/qwen35base_seed23_random100' \
  --harbor-dataset benchmarks/swe_bench_verified/datasets/seed23_random_100 \
  --n-tasks 100 \
  --n-concurrent 16 \
  --step-limit 200
