FROM ubuntu:24.04

ARG CLAUDE_CODE_VERSION=2.1.197
ARG CODEX_CLI_VERSION=0.142.5

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH="/data/RSIBench-Data/.venv/bin:/root/.local/bin:/usr/local/bin:/usr/bin:/bin"

RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    ca-certificates \
    curl \
    git \
    openssh-client \
    python3.12 \
    python3.12-venv \
    python3-pip \
    build-essential \
    pkg-config \
    ripgrep \
    tmux \
    jq \
    unzip \
    xz-utils \
    procps \
    coreutils \
    findutils \
    sed \
    gawk \
    grep \
    nodejs \
    npm \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}"
RUN npm install -g "@openai/codex@${CODEX_CLI_VERSION}"

WORKDIR /data/RSIBench-Data
