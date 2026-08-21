"""Fixed E2B template for SDK-backed Tinker proxy sandboxes."""

from __future__ import annotations

import sys
from pathlib import Path

from e2b import Template
from e2b.template.logger import LogEntry

PROXY_TEMPLATE_NAME = "rsibench-data-training-proxy-v2"
PROXY_TEMPLATE_CPU_COUNT = 4
PROXY_TEMPLATE_MEMORY_MB = 8192
_DOCKERFILE = Path(__file__).resolve().parent / "proxy_template" / "Dockerfile"


def ensure_proxy_template(*, force: bool = False) -> str:
    """Build the fixed proxy template once; return the template alias."""
    if not force and Template.exists(PROXY_TEMPLATE_NAME):
        return PROXY_TEMPLATE_NAME
    action = "rebuilding" if force else "building"
    print(
        f"E2B proxy template {PROXY_TEMPLATE_NAME!r} {action} from {_DOCKERFILE}",
        file=sys.stderr,
        flush=True,
    )
    template = Template().from_dockerfile(str(_DOCKERFILE))
    Template.build(
        template,
        PROXY_TEMPLATE_NAME,
        cpu_count=PROXY_TEMPLATE_CPU_COUNT,
        memory_mb=PROXY_TEMPLATE_MEMORY_MB,
        skip_cache=force,
        on_build_logs=_print_build_log,
    )
    return PROXY_TEMPLATE_NAME


def _print_build_log(entry: LogEntry) -> None:
    message = getattr(entry, "message", "")
    level = getattr(entry, "level", "info")
    if message and level != "debug":
        print(f"[e2b-template:{level}] {message}", file=sys.stderr, flush=True)
