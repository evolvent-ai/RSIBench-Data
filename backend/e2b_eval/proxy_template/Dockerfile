FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/opt/hf-cache
ENV TRANSFORMERS_CACHE=/opt/hf-cache

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      git \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir \
      "fireworks-ai[training]==1.2.9" \
      tinker==0.23.0 \
      transformers \
      tokenizers \
      huggingface-hub \
      hf-xet

RUN printf '%s\n' \
      'from transformers import AutoTokenizer' \
      '' \
      'for model in (' \
      '    "Qwen/Qwen3.6-35B-A3B",' \
      '    "Qwen/Qwen3.5-35B-A3B-Base",' \
      '    "Qwen/Qwen3.5-9B",' \
      '    "Qwen/Qwen3.5-4B",' \
      '):' \
      '    try:' \
      '        AutoTokenizer.from_pretrained(model, trust_remote_code=True)' \
      '        print(f"prewarmed tokenizer: {model}")' \
      '    except Exception as exc:' \
      '        print(f"skipped tokenizer prewarm for {model}: {type(exc).__name__}: {exc}")' \
      > /tmp/prewarm_tokenizers.py \
    && python /tmp/prewarm_tokenizers.py \
    && rm /tmp/prewarm_tokenizers.py

RUN chmod -R a+rX /opt/hf-cache
