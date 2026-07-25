#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
cd "$REPO_ROOT"
set -a
source .env
set +a
exec .venv/bin/python -m backend.e2b_eval \
  --model-path Qwen/Qwen3.5-35B-A3B-Base \
  --base-model Qwen/Qwen3.5-35B-A3B-Base \
  --run-dir "benchmarks/swe_bench_multilingual/runs/qwen35base_seed23_random100" \
  --harbor-dataset benchmarks/swe_bench_multilingual/datasets/seed23_random_100 \
  --harbor-agent mini-swe-agent \
  --agent-config-profile mini_swe_agent \
  --n-tasks 100 \
  --n-concurrent 32 \
  --step-limit 200
