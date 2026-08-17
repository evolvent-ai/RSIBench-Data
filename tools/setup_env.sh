#!/usr/bin/env bash
set -euo pipefail

if ! command -v uv >/dev/null 2>&1; then
  # `pip install --user` is unavailable when the caller is already inside a
  # virtual environment. Keep the bootstrap isolated inside this repository.
  python3 -m venv .uv-bootstrap
  .uv-bootstrap/bin/python -m pip install uv
  export PATH="$PWD/.uv-bootstrap/bin:$PATH"
fi

uv venv --python 3.12 --allow-existing .venv
source .venv/bin/activate
uv pip install \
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

echo "RSIBench-Data Tinker environment installed."
echo "Set TINKER_API_KEY and E2B_API_KEY in .env before running real training or eval."
