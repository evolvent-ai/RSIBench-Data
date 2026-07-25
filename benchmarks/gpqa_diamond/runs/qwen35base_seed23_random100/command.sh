#!/usr/bin/env bash
set -euo pipefail
cd /data/RSIBench-Data
set -a
source .env
set +a
source .venv/bin/activate
PYTHONPATH=/data/RSIBench-Data python -m backend.e2b_eval \
  --model-path Qwen/Qwen3.5-35B-A3B-Base \
  --base-model Qwen/Qwen3.5-35B-A3B-Base \
  --run-dir benchmarks/gpqa_diamond/runs/qwen35base_seed23_random100/harbor \
  --harbor-dataset benchmarks/gpqa_diamond/datasets/seed23_random_100 \
  --harbor-agent terminus-2 \
  --agent-config-profile terminus_2 \
  --n-tasks 100 \
  --n-concurrent 32 \
  --step-limit 200
