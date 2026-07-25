#!/usr/bin/env python3
"""Claude/Anthropic client wrapper that records data-generation API usage.

Data-agent scripts should use this wrapper for direct Claude/Anthropic calls so
the experiment records include true API token usage from the response.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

try:
    from runner.lib.env_loader import load_repo_env
except ModuleNotFoundError:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from runner.lib.env_loader import load_repo_env


DEFAULT_ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 1024
TOKEN_KEYS = (
    "input_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
    "output_tokens",
)


def create_message(
    *,
    messages: list[dict[str, Any]],
    model: str | None = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    source: str = "datagen_script",
    usage_log_path: str | Path | None = None,
    timeout_sec: int = 120,
    **kwargs: Any,
) -> dict[str, Any]:
    """Call Anthropic Messages API and append response usage to JSONL."""
    load_repo_env(override=False)
    resolved_model = model or os.environ.get("DATA_AGENT_ROLL_MODEL") or os.environ.get("ANTHROPIC_MODEL")
    if not resolved_model:
        raise RuntimeError("DATA_AGENT_ROLL_MODEL or ANTHROPIC_MODEL is required")

    payload = {"model": resolved_model, "max_tokens": max_tokens, "messages": messages}
    payload.update({key: value for key, value in kwargs.items() if value is not None})
    response = anthropic_messages_create(payload, timeout_sec=timeout_sec)
    append_usage_log(
        response,
        source=source,
        usage_log_path=usage_log_path,
        request_model=resolved_model,
    )
    return response


def anthropic_messages_create(payload: dict[str, Any], *, timeout_sec: int = 120) -> dict[str, Any]:
    load_repo_env(override=False)
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is required")
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
    url = anthropic_messages_url(base_url)
    headers = {
        "content-type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": os.environ.get("ANTHROPIC_VERSION", DEFAULT_ANTHROPIC_VERSION),
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_sec) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Anthropic API error {exc.code}: {body}") from exc


def anthropic_messages_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1/messages"):
        return base
    if base.endswith("/v1"):
        return f"{base}/messages"
    return f"{base}/v1/messages"


def append_usage_log(
    response: dict[str, Any],
    *,
    source: str = "datagen_script",
    usage_log_path: str | Path | None = None,
    request_model: str | None = None,
) -> None:
    path = Path(
        usage_log_path
        or os.environ.get("DATA_AGENT_API_USAGE_LOG")
        or os.environ.get("RSIBENCH_DATA_AGENT_API_USAGE_LOG", "")
    )
    if not str(path):
        return

    usage = response.get("usage") if isinstance(response, dict) else None
    counts = usage_counts(usage)
    model = string_value(response.get("model")) or request_model
    record: dict[str, Any] = {
        "timestamp": int(time.time()),
        "source": source,
        "model": model,
        "response_id": response.get("id"),
        "stop_reason": response.get("stop_reason"),
        **counts,
        "total_tokens": total_tokens(counts),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def usage_counts(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {key: 0 for key in TOKEN_KEYS}
    counts = {key: int_or_zero(value.get(key)) for key in TOKEN_KEYS}
    if counts["cache_creation_input_tokens"] == 0 and isinstance(value.get("cache_creation"), dict):
        cache_creation = value["cache_creation"]
        counts["cache_creation_input_tokens"] = (
            int_or_zero(cache_creation.get("ephemeral_5m_input_tokens"))
            + int_or_zero(cache_creation.get("ephemeral_1h_input_tokens"))
        )
    return counts


def total_tokens(counts: dict[str, int]) -> int:
    return sum(int_or_zero(counts.get(key)) for key in TOKEN_KEYS)


def int_or_zero(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return 0
    return 0


def string_value(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", help="Single user prompt for a quick call.")
    parser.add_argument("--messages-json", help="JSON list of Anthropic messages.")
    parser.add_argument("--model")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--source", default="datagen_script")
    parser.add_argument("--usage-log-path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.messages_json:
        messages = json.loads(args.messages_json)
    elif args.prompt:
        messages = [{"role": "user", "content": args.prompt}]
    else:
        raise SystemExit("set --prompt or --messages-json")
    if not isinstance(messages, list):
        raise SystemExit("--messages-json must decode to a list")
    response = create_message(
        messages=messages,
        model=args.model,
        max_tokens=args.max_tokens,
        source=args.source,
        usage_log_path=args.usage_log_path,
    )
    print(json.dumps(response, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
