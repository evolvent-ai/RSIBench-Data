#!/usr/bin/env python3
"""Create a local Harbor dataset whose E2B images preinstall mini-swe-agent."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

MARKER = "# datagenbench-mini-swe-agent-preinstall:v1"
PREINSTALL_BLOCK = r"""

# datagenbench-mini-swe-agent-preinstall:v1
USER root
ENV DEBIAN_FRONTEND=noninteractive
RUN if command -v apt-get >/dev/null 2>&1; then \
      apt-get update && apt-get install -y --no-install-recommends curl build-essential git && \
      rm -rf /var/lib/apt/lists/*; \
    elif command -v apk >/dev/null 2>&1; then \
      apk add --no-cache curl bash build-base git python3 py3-pip; \
    elif command -v yum >/dev/null 2>&1; then \
      yum install -y curl git gcc make; \
    elif command -v dnf >/dev/null 2>&1; then \
      dnf install -y curl git gcc make; \
    fi
RUN set -eux; \
    export PATH="/root/.local/bin:$PATH"; \
    if ! command -v uv >/dev/null 2>&1; then \
      curl -LsSf https://astral.sh/uv/0.7.13/install.sh | sh; \
    fi; \
    uv tool install mini-swe-agent==2.4.5 --with 'litellm==1.91.0'; \
    mini-swe-agent --help >/dev/null
ENV PATH="/root/.local/bin:${PATH}"
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if output.exists():
        raise SystemExit(f"output already exists: {output}")
    shutil.copytree(source, output)
    dockerfiles = sorted(output.glob("*/environment/Dockerfile"))
    if not dockerfiles:
        raise SystemExit(f"no task Dockerfiles found under {output}")
    for dockerfile in dockerfiles:
        content = dockerfile.read_text(encoding="utf-8")
        if MARKER not in content:
            dockerfile.write_text(content.rstrip() + PREINSTALL_BLOCK + "\n", encoding="utf-8")
    print(f"prepared_dataset={output}")
    print(f"patched_dockerfiles={len(dockerfiles)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
