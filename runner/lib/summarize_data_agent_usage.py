#!/usr/bin/env python3
"""Summarize data-agent orchestrator and rollout/API usage for experiment records.

This is accounting only. It does not enforce or modify the Tinker budget.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from collections.abc import Iterator
from typing import Any


SCHEMA_VERSION = 1
TOKEN_KEYS = (
    "input_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
    "output_tokens",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--api-usage-log", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    session_dir = args.session_dir
    output = args.output or session_dir / "data_agent_usage.json"
    api_usage_log = args.api_usage_log or session_dir / "data_agent_api_usage.jsonl"
    summary = {
        "schema_version": SCHEMA_VERSION,
        "run_id": session_dir.name,
        "generated_at": int(time.time()),
        "claude_code_orchestrator_usage": summarize_claude_code(session_dir),
        "datagen_script_api_usage": summarize_datagen_script_usage(api_usage_log, session_dir),
    }
    codex_usage = summarize_codex(session_dir)
    if codex_usage["num_turn_completed"]:
        summary["codex_orchestrator_usage"] = codex_usage
    kimi_usage = summarize_kimi_code(session_dir)
    if kimi_usage["num_usage_records"]:
        summary["kimi_code_orchestrator_usage"] = kimi_usage
    deepseek_usage = summarize_deepseek_harness(session_dir)
    if deepseek_usage["num_assistant_messages"] or deepseek_usage["num_compaction_calls"]:
        summary["deepseek_harness_orchestrator_usage"] = deepseek_usage
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(output)
    return 0


def summarize_claude_code(session_dir: Path) -> dict[str, Any]:
    totals = empty_usage()
    by_model: dict[str, dict[str, Any]] = {}
    cost_usd = 0.0
    saw_cost = False
    source_files: list[str] = []
    files_without_result: list[str] = []
    num_result_events = 0

    for path in claude_log_paths(session_dir):
        result_events_in_file = 0
        for item in iter_jsonl(path):
            if not isinstance(item, dict) or item.get("type") != "result":
                continue
            result_events_in_file += 1
            num_result_events += 1
            add_usage(totals, usage_counts(item.get("usage")))
            value = numeric(item.get("total_cost_usd"))
            if value is not None:
                cost_usd += value
                saw_cost = True
            merge_model_usage(by_model, item.get("modelUsage"))
        if result_events_in_file:
            source_files.append(relative_path(path, session_dir))
        else:
            files_without_result.append(relative_path(path, session_dir))

    return {
        **totals,
        "total_tokens": total_tokens(totals),
        "cost_usd": cost_usd if saw_cost else 0.0,
        "num_result_events": num_result_events,
        "source_files": source_files,
        "files_without_result": files_without_result,
        "by_model": by_model,
    }


def summarize_datagen_script_usage(path: Path, session_dir: Path) -> dict[str, Any]:
    totals = empty_usage()
    by_model: dict[str, dict[str, Any]] = {}
    cost_usd = 0.0
    saw_cost = False
    num_calls = 0
    invalid_lines = 0

    if path.exists():
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    invalid_lines += 1
                    continue
                if not isinstance(item, dict):
                    invalid_lines += 1
                    continue
                counts = usage_counts(item.get("usage") if isinstance(item.get("usage"), dict) else item)
                add_usage(totals, counts)
                num_calls += 1

                value = first_numeric(item, "cost_usd", "total_cost_usd", "estimated_cost_usd")
                if value is not None:
                    cost_usd += value
                    saw_cost = True

                model = string_value(item.get("model")) or string_value(item.get("model_id"))
                if model:
                    model_totals = by_model.setdefault(model, empty_model_usage())
                    add_usage(model_totals, counts)
                    model_cost = numeric(model_totals.get("cost_usd")) or 0.0
                    if value is not None:
                        model_totals["cost_usd"] = model_cost + value

    return {
        **totals,
        "total_tokens": total_tokens(totals),
        "cost_usd": cost_usd if saw_cost else None,
        "num_calls": num_calls,
        "invalid_lines": invalid_lines,
        "source_file": relative_path(path, session_dir),
        "by_model": by_model,
    }


def summarize_codex(session_dir: Path) -> dict[str, Any]:
    totals = {
        "input_tokens": 0,
        "cached_input_tokens": 0,
        "output_tokens": 0,
        "reasoning_output_tokens": 0,
    }
    source_files: list[str] = []
    files_without_turn_completed: list[str] = []
    num_turn_completed = 0

    for path in claude_log_paths(session_dir):
        turn_completed_in_file = 0
        for item in iter_jsonl(path):
            if not isinstance(item, dict) or item.get("type") != "turn.completed":
                continue
            usage = item.get("usage")
            if not isinstance(usage, dict):
                continue
            turn_completed_in_file += 1
            num_turn_completed += 1
            totals["input_tokens"] += int_or_zero(usage.get("input_tokens"))
            totals["cached_input_tokens"] += int_or_zero(usage.get("cached_input_tokens"))
            totals["output_tokens"] += int_or_zero(usage.get("output_tokens"))
            totals["reasoning_output_tokens"] += int_or_zero(usage.get("reasoning_output_tokens"))
        if turn_completed_in_file:
            source_files.append(relative_path(path, session_dir))
        elif path.exists():
            files_without_turn_completed.append(relative_path(path, session_dir))

    return {
        **totals,
        "total_tokens": totals["input_tokens"] + totals["output_tokens"],
        "num_turn_completed": num_turn_completed,
        "source_files": source_files,
        "files_without_turn_completed": files_without_turn_completed,
    }


def summarize_kimi_code(session_dir: Path) -> dict[str, Any]:
    totals = empty_usage()
    by_model: dict[str, dict[str, Any]] = {}
    source_files: list[str] = []
    files_without_usage_records: list[str] = []
    num_usage_records = 0

    for path in sorted((session_dir / "kimi_code_home").glob("sessions/**/wire.jsonl"), key=natural_key):
        usage_records_in_file = 0
        model_aliases: dict[str, str] = {}
        for item in iter_jsonl(path):
            if not isinstance(item, dict):
                continue
            if item.get("type") == "llm.request":
                model = string_value(item.get("model"))
                alias = string_value(item.get("modelAlias"))
                if model and alias:
                    model_aliases[alias] = model
                continue
            if item.get("type") == "usage.record":
                counts = kimi_usage_counts(item.get("usage"))
                if not any(counts.values()):
                    continue
                usage_records_in_file += 1
                num_usage_records += 1
                add_usage(totals, counts)

                raw_model = string_value(item.get("model")) or "unknown"
                model = model_aliases.get(raw_model, raw_model)
                model_totals = by_model.setdefault(model, empty_model_usage())
                add_usage(model_totals, counts)
                continue

        if usage_records_in_file:
            source_files.append(relative_path(path, session_dir))
        else:
            files_without_usage_records.append(relative_path(path, session_dir))

    return {
        **totals,
        "total_tokens": total_tokens(totals),
        "cost_usd": None,
        "num_usage_records": num_usage_records,
        "source_kind": "kimi_code_wire_jsonl",
        "source_files": source_files,
        "files_without_usage_records": files_without_usage_records,
        "by_model": by_model,
    }


def summarize_deepseek_harness(session_dir: Path) -> dict[str, Any]:
    totals = {
        **empty_usage(),
        "reasoning_output_tokens": 0,
    }
    by_model: dict[str, dict[str, int]] = {}
    source_files: list[str] = []
    files_without_usage_events: list[str] = []
    num_assistant_messages = 0
    num_compaction_calls = 0

    session_root = session_dir / "deepseek_sessions"
    paths = sorted(session_root.rglob("*.jsonl")) if session_root.exists() else []
    for path in paths:
        usage_events_in_file = 0
        for item in iter_jsonl(path):
            if not isinstance(item, dict):
                continue
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            usage = data.get("usage")
            if item.get("type") == "assistant/message":
                if not isinstance(usage, dict):
                    continue
                message = data.get("message")
                source = message.get("source") if isinstance(message, dict) else None
                model = string_value(source.get("model")) if isinstance(source, dict) else None
                num_assistant_messages += 1
            elif item.get("type") == "compaction/summary" and data.get("llmStreamCall") is True:
                model = string_value(data.get("model"))
                num_compaction_calls += 1
                if not isinstance(usage, dict):
                    continue
            else:
                continue

            counts = deepseek_usage_counts(usage)
            add_usage(totals, counts)
            totals["reasoning_output_tokens"] += counts["reasoning_output_tokens"]
            usage_events_in_file += 1

            if model:
                model_totals = by_model.setdefault(
                    model,
                    {**empty_usage(), "reasoning_output_tokens": 0},
                )
                add_usage(model_totals, counts)
                model_totals["reasoning_output_tokens"] += counts["reasoning_output_tokens"]

        relative = relative_path(path, session_dir)
        if usage_events_in_file:
            source_files.append(relative)
        else:
            files_without_usage_events.append(relative)

    return {
        **totals,
        "total_tokens": total_tokens(totals),
        "num_assistant_messages": num_assistant_messages,
        "num_compaction_calls": num_compaction_calls,
        "source_files": source_files,
        "files_without_usage_events": files_without_usage_events,
        "by_model": by_model,
    }

def claude_log_paths(session_dir: Path) -> list[Path]:
    paths = []
    initial = session_dir / "agent_initial.jsonl"
    if initial.exists():
        paths.append(initial)
    paths.extend(sorted(session_dir.glob("agent_continue_*.jsonl"), key=natural_key))
    return paths


def natural_key(path: Path) -> list[Any]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.name)]


def iter_jsonl(path: Path) -> Iterator[Any]:
    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
    except FileNotFoundError:
        return


def usage_counts(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return empty_usage()
    counts = {key: int_or_zero(value.get(key)) for key in TOKEN_KEYS}
    if counts["cache_creation_input_tokens"] == 0 and isinstance(value.get("cache_creation"), dict):
        cache_creation = value["cache_creation"]
        counts["cache_creation_input_tokens"] = (
            int_or_zero(cache_creation.get("ephemeral_5m_input_tokens"))
            + int_or_zero(cache_creation.get("ephemeral_1h_input_tokens"))
        )
    return counts


def kimi_usage_counts(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return empty_usage()
    return {
        "input_tokens": int_or_zero(value.get("inputOther")) + int_or_zero(value.get("input_other")),
        "cache_creation_input_tokens": int_or_zero(value.get("inputCacheCreation"))
        + int_or_zero(value.get("input_cache_creation")),
        "cache_read_input_tokens": int_or_zero(value.get("inputCacheRead"))
        + int_or_zero(value.get("input_cache_read")),
        "output_tokens": int_or_zero(value.get("output")) + int_or_zero(value.get("output_tokens")),
    }


def deepseek_usage_counts(value: dict[str, Any]) -> dict[str, int]:
    return {
        "input_tokens": int_or_zero(value.get("inputTokens")),
        "cache_creation_input_tokens": int_or_zero(value.get("cacheWriteTokens")),
        "cache_read_input_tokens": int_or_zero(value.get("cacheReadTokens")),
        "output_tokens": int_or_zero(value.get("outputTokens")),
        "reasoning_output_tokens": int_or_zero(value.get("reasoningTokens")),
    }


def merge_model_usage(target: dict[str, dict[str, Any]], value: Any) -> None:
    if not isinstance(value, dict):
        return
    for model, raw in value.items():
        if not isinstance(raw, dict):
            continue
        model_totals = target.setdefault(str(model), empty_model_usage())
        counts = {
            "input_tokens": int_or_zero(raw.get("inputTokens", raw.get("input_tokens"))),
            "cache_creation_input_tokens": int_or_zero(
                raw.get("cacheCreationInputTokens", raw.get("cache_creation_input_tokens"))
            ),
            "cache_read_input_tokens": int_or_zero(
                raw.get("cacheReadInputTokens", raw.get("cache_read_input_tokens"))
            ),
            "output_tokens": int_or_zero(raw.get("outputTokens", raw.get("output_tokens"))),
        }
        add_usage(model_totals, counts)
        cost = numeric(raw.get("costUSD", raw.get("cost_usd")))
        if cost is not None:
            model_totals["cost_usd"] = (numeric(model_totals.get("cost_usd")) or 0.0) + cost
        model_totals["web_search_requests"] = int_or_zero(model_totals.get("web_search_requests")) + int_or_zero(
            raw.get("webSearchRequests", raw.get("web_search_requests"))
        )


def empty_usage() -> dict[str, int]:
    return {key: 0 for key in TOKEN_KEYS}


def empty_model_usage() -> dict[str, Any]:
    return {
        **empty_usage(),
        "cost_usd": 0.0,
        "web_search_requests": 0,
    }


def add_usage(target: dict[str, Any], source: dict[str, int]) -> None:
    for key in TOKEN_KEYS:
        target[key] = int_or_zero(target.get(key)) + int_or_zero(source.get(key))


def total_tokens(counts: dict[str, Any]) -> int:
    return sum(int_or_zero(counts.get(key)) for key in TOKEN_KEYS)


def first_numeric(data: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = numeric(data.get(key))
        if value is not None:
            return value
    return None


def numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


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


def relative_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
