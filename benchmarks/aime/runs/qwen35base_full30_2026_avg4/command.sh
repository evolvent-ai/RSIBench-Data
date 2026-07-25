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
  --run-dir benchmarks/aime/runs/qwen35base_full30_2026_avg4/harbor \
  --harbor-dataset benchmarks/aime/datasets/full_30_2026 \
  --harbor-agent terminus-2 \
  --agent-config-profile terminus_2 \
  --n-tasks 30 \
  --n-concurrent 32 \
  --n-attempts 4 \
  --step-limit 200
