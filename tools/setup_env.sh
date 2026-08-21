#!/usr/bin/env bash
set -euo pipefail

if ! command -v uv >/dev/null 2>&1; then
  python3 -m pip install --user uv
fi

uv venv --python 3.12 --allow-existing .venv
source .venv/bin/activate
uv pip install \
  'fireworks-ai[training]>=1.2.9' \
  tinker \
  tinker-cookbook \
  'click<8.3' \
  requests \
  datasets \
  'harbor @ git+https://github.com/harbor-framework/harbor.git@4c66aa603faf6bd565d9c4e7cb29d0a6fb25e961' \
  e2b \
  openai \
  socksio \
  'swebench>=4.1.0' \
  'harbor-swebench-multilingual-adapter @ git+https://github.com/harbor-framework/harbor.git#subdirectory=adapters/swebench_multilingual'

echo "RSIBench-Data training environment installed."
echo "Set E2B_API_KEY and the selected training backend credentials in .env before a real run."
