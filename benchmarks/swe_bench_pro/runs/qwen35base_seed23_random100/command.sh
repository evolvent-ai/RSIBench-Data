#!/usr/bin/env bash
set -euo pipefail
cd /mnt/data/RSIBench-Data
set -a
source .env
set +a
source .venv/bin/activate
PYTHONPATH=/mnt/data/RSIBench-Data python -m backend.e2b_eval \
  --model-path Qwen/Qwen3.5-35B-A3B-Base \
  --base-model Qwen/Qwen3.5-35B-A3B-Base \
  --run-dir benchmarks/swe_bench_pro/runs/qwen35base_seed23_random100/harbor \
  --harbor-dataset benchmarks/swe_bench_pro/datasets/seed23_random_100 \
  --harbor-agent mini-swe-agent \
  --agent-config-profile mini_swe_agent \
  --n-tasks 100 \
  --n-concurrent 32 \
  --step-limit 200
