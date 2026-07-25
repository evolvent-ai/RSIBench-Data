#!/usr/bin/env python3
"""Validate a data agent's optional Tinker run_config.json and emit exports."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any


TINKER_PROXY_MAX_CONTEXT_TOKENS = 65536
TINKER_PROXY_MAX_TOKENS = 4096
TINKER_PROXY_MAX_PROMPT_TOKENS = (
    TINKER_PROXY_MAX_CONTEXT_TOKENS - TINKER_PROXY_MAX_TOKENS - 1
)


DEFAULTS = {
    "train_max_steps": 1,
    "train_max_length": 65536,
    "train_learning_rate": "1e-4",
    "train_batch_size": 1,
    "train_gradient_accumulation_steps": 1,
    "train_weight_decay": 0.0,
    "train_grad_clip_norm": 0.0,
    "train_lora_rank": 8,
    "train_seed": 0,
    "train_max_records": 0,
    "train_on_all_assistant": False,
    "tinker_proxy_max_context_tokens": TINKER_PROXY_MAX_CONTEXT_TOKENS,
    "tinker_proxy_max_prompt_tokens": TINKER_PROXY_MAX_PROMPT_TOKENS,
    "tinker_proxy_max_tokens": TINKER_PROXY_MAX_TOKENS,
    "tinker_temperature": 1.0,
    "tinker_top_p": 0.95,
    "tinker_top_k": 20,
    "eval_step_limit": 200,
    "n_concurrent": 32,
    "eval_timeout_sec": 0,
}

FIXED_EVAL_KEYS = {
    "tinker_proxy_max_context_tokens": TINKER_PROXY_MAX_CONTEXT_TOKENS,
    "tinker_proxy_max_prompt_tokens": TINKER_PROXY_MAX_PROMPT_TOKENS,
    "tinker_proxy_max_tokens": TINKER_PROXY_MAX_TOKENS,
    "tinker_temperature": 1.0,
    "tinker_top_p": 0.95,
    "tinker_top_k": 20,
}

INT_RANGES = {
    "train_max_steps": (1, 100000),
    "train_max_length": (1024, 65536),
    "train_batch_size": (1, 128),
    "train_gradient_accumulation_steps": (1, 128),
    "train_lora_rank": (1, 256),
    "train_seed": (0, 2**31 - 1),
    "train_max_records": (0, 1000000),
    "tinker_proxy_max_context_tokens": (4096, 65536),
    "tinker_proxy_max_prompt_tokens": (1024, 65536),
    "tinker_proxy_max_tokens": (1, 32768),
    "tinker_top_k": (-1, 1000),
    "eval_step_limit": (0, 100000),
    "n_concurrent": (1, 32),
    "eval_timeout_sec": (0, 86400),
}

FLOAT_RANGES = {
    "train_learning_rate": (1e-8, 1e-2),
    "train_weight_decay": (0.0, 1.0),
    "train_grad_clip_norm": (0.0, 100.0),
    "tinker_temperature": (0.0, 2.0),
    "tinker_top_p": (0.0, 1.0),
}

OPTIONAL_INT_RANGES = {
    "n_tasks": (1, 100000),
}

BOOL_KEYS = {"train_on_all_assistant"}
LEGACY_KEY_ALIASES = {"mini_swe_step_limit": "eval_step_limit"}
ALLOWED_KEYS = (
    set(DEFAULTS)
    | set(INT_RANGES)
    | set(FLOAT_RANGES)
    | set(OPTIONAL_INT_RANGES)
    | BOOL_KEYS
    | set(LEGACY_KEY_ALIASES)
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="Path to data-agent run_config.json.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config, errors = load_and_validate(Path(args.path))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    emit_shell_exports(config)
    return 0


def load_and_validate(path: Path) -> tuple[dict[str, Any], list[str]]:
    defaults = defaults_for_env()
    if not path.exists():
        return defaults, []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {}, [f"{path}: invalid JSON: {exc}"]
    if not isinstance(raw, dict):
        return {}, [f"{path}: config must be a JSON object"]

    errors: list[str] = []
    raw_config = normalize_legacy_keys(raw, errors)

    config = dict(defaults)
    config.update(raw_config)

    for key in sorted(set(raw) - ALLOWED_KEYS):
        errors.append(f"{path}: unsupported run_config key: {key}")

    for key, (min_value, max_value) in INT_RANGES.items():
        value = config.get(key)
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{path}: {key} must be an integer")
        elif not min_value <= value <= max_value:
            errors.append(f"{path}: {key} must be between {min_value} and {max_value}")

    if (
        isinstance(config.get("n_concurrent"), int)
        and not isinstance(config.get("n_concurrent"), bool)
        and config["n_concurrent"] not in {1, 2, 4, 8, 16, 32}
    ):
        errors.append(f"{path}: n_concurrent must be one of: 1, 2, 4, 8, 16, 32")

    if (
        isinstance(config.get("tinker_proxy_max_prompt_tokens"), int)
        and isinstance(config.get("tinker_proxy_max_context_tokens"), int)
        and config["tinker_proxy_max_prompt_tokens"] > config["tinker_proxy_max_context_tokens"]
    ):
        errors.append(f"{path}: tinker_proxy_max_prompt_tokens cannot exceed tinker_proxy_max_context_tokens")

    if (
        isinstance(config.get("tinker_proxy_max_prompt_tokens"), int)
        and isinstance(config.get("tinker_proxy_max_tokens"), int)
        and isinstance(config.get("tinker_proxy_max_context_tokens"), int)
        and config["tinker_proxy_max_prompt_tokens"] + config["tinker_proxy_max_tokens"]
        >= config["tinker_proxy_max_context_tokens"]
    ):
        errors.append(
            f"{path}: tinker_proxy_max_prompt_tokens + tinker_proxy_max_tokens "
            "must be less than tinker_proxy_max_context_tokens"
        )

    for key, (min_value, max_value) in FLOAT_RANGES.items():
        value = config.get(key)
        parsed = parse_float(value)
        if parsed is None:
            errors.append(f"{path}: {key} must be a number")
        elif not min_value <= parsed <= max_value:
            errors.append(f"{path}: {key} must be between {min_value:g} and {max_value:g}")
        else:
            config[key] = value if isinstance(value, str) else parsed

    for key, (min_value, max_value) in OPTIONAL_INT_RANGES.items():
        value = config.get(key)
        if value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{path}: {key} must be an integer or null")
        elif not min_value <= value <= max_value:
            errors.append(f"{path}: {key} must be between {min_value} and {max_value}")

    for key in BOOL_KEYS:
        if not isinstance(config.get(key), bool):
            errors.append(f"{path}: {key} must be true or false")

    for key, expected in FIXED_EVAL_KEYS.items():
        if key in raw and not values_equal(config.get(key), expected):
            errors.append(f"{path}: {key} is fixed at {expected!r} for official-eval-matched attempts")

    expected_step_limit = defaults["eval_step_limit"]
    step_limit_key = "eval_step_limit" if "eval_step_limit" in raw else "mini_swe_step_limit"
    if any(key in raw for key in ("eval_step_limit", "mini_swe_step_limit")) and not values_equal(
        config.get("eval_step_limit"),
        expected_step_limit,
    ):
        errors.append(
            f"{path}: {step_limit_key} is fixed at {expected_step_limit!r} "
            "for official-eval-matched attempts"
        )

    if os.environ.get("DGB_FORCE_OFFICIAL_EVAL") == "1":
        official_eval_keys = {
            "n_tasks": parse_int_env("DGB_OFFICIAL_EVAL_N_TASKS", 100),
            "n_concurrent": parse_int_env("DGB_OFFICIAL_EVAL_N_CONCURRENT", 32),
            "eval_timeout_sec": 0,
        }
        for key, expected in official_eval_keys.items():
            if key in raw and not values_equal(config.get(key), expected):
                errors.append(f"{path}: {key} is fixed at {expected!r} for official eval attempts")

    config["mini_swe_step_limit"] = config["eval_step_limit"]
    return config, errors


def defaults_for_env() -> dict[str, Any]:
    defaults = dict(DEFAULTS)
    if os.environ.get("DGB_FORCE_OFFICIAL_EVAL") == "1":
        defaults["eval_step_limit"] = parse_int_env(
            "DGB_OFFICIAL_EVAL_STEP_LIMIT",
            DEFAULTS["eval_step_limit"],
        )
    defaults["mini_swe_step_limit"] = defaults["eval_step_limit"]
    return defaults


def normalize_legacy_keys(raw: dict[str, Any], errors: list[str]) -> dict[str, Any]:
    normalized = {
        key: value
        for key, value in raw.items()
        if key not in LEGACY_KEY_ALIASES
    }
    for legacy_key, canonical_key in LEGACY_KEY_ALIASES.items():
        if legacy_key not in raw:
            continue
        if canonical_key in raw and not values_equal(raw[legacy_key], raw[canonical_key]):
            errors.append(
                f"run_config cannot set both {canonical_key} and {legacy_key} "
                "to different values"
            )
            continue
        normalized.setdefault(canonical_key, raw[legacy_key])
    return normalized


def emit_shell_exports(config: dict[str, Any]) -> None:
    values = {
        "TRAIN_MAX_STEPS": config["train_max_steps"],
        "TRAIN_MAX_LENGTH": config["train_max_length"],
        "TRAIN_LEARNING_RATE": config["train_learning_rate"],
        "TRAIN_BATCH_SIZE": config["train_batch_size"],
        "TRAIN_GRADIENT_ACCUMULATION_STEPS": config["train_gradient_accumulation_steps"],
        "TRAIN_WEIGHT_DECAY": config["train_weight_decay"],
        "TRAIN_GRAD_CLIP_NORM": config["train_grad_clip_norm"],
        "TRAIN_LORA_RANK": config["train_lora_rank"],
        "TRAIN_SEED": config["train_seed"],
        "TRAIN_MAX_RECORDS": config["train_max_records"],
        "TRAIN_ON_ALL_ASSISTANT": "1" if config["train_on_all_assistant"] else "0",
        "TINKER_PROXY_MAX_CONTEXT_TOKENS": config["tinker_proxy_max_context_tokens"],
        "TINKER_PROXY_MAX_PROMPT_TOKENS": config["tinker_proxy_max_prompt_tokens"],
        "TINKER_PROXY_MAX_TOKENS": config["tinker_proxy_max_tokens"],
        "TINKER_PROXY_TEMPERATURE": config["tinker_temperature"],
        "TINKER_PROXY_TOP_P": config["tinker_top_p"],
        "TINKER_PROXY_TOP_K": config["tinker_top_k"],
        "HARBOR_EVAL_STEP_LIMIT": config["eval_step_limit"],
        "HARBOR_MINI_SWE_STEP_LIMIT": config["eval_step_limit"],
        "N_CONCURRENT": config["n_concurrent"],
        "EVAL_TIMEOUT_SEC": config["eval_timeout_sec"],
    }
    if config.get("n_tasks") is not None:
        values["N_TASKS"] = config["n_tasks"]
    for key, value in values.items():
        print(f"export {key}={shlex.quote(str(value))}")


def parse_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            return None
    return None


def values_equal(value: Any, expected: Any) -> bool:
    if isinstance(expected, float):
        parsed = parse_float(value)
        return parsed is not None and abs(parsed - expected) < 1e-12
    return value == expected


def parse_int_env(name: str, default: int) -> int:
    value = os.environ.get(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


if __name__ == "__main__":
    raise SystemExit(main())
