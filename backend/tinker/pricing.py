"""Shared training-backend token-price helpers.

Prices are USD per million tokens. Keep environment overrides so benchmark
runs can pin a price even if the public pricing table changes.
"""

from __future__ import annotations

import os
from typing import Literal


PriceKind = Literal["prefill", "sample", "train"]
TrainingBackend = Literal["tinker", "fireworks"]


DEFAULT_PRICES_PER_1M: dict[str, dict[PriceKind, float]] = {
    "Qwen/Qwen3.5-35B-A3B-Base": {
        "prefill": 0.36,
        "sample": 0.89,
        "train": 1.07,
    },
    "Qwen/Qwen3.6-35B-A3B": {
        "prefill": 0.36,
        "sample": 0.89,
        "train": 1.07,
    },
}


ENV_BY_BACKEND: dict[TrainingBackend, dict[PriceKind, str]] = {
    "tinker": {
        "prefill": "TINKER_PROXY_PREFILL_USD_PER_1M",
        "sample": "TINKER_PROXY_SAMPLE_USD_PER_1M",
        "train": "TINKER_TRAIN_USD_PER_1M_TOKENS",
    },
    "fireworks": {
        "prefill": "FIREWORKS_SERVERLESS_PREFILL_USD_PER_1M",
        "sample": "FIREWORKS_SERVERLESS_SAMPLE_USD_PER_1M",
        "train": "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M",
    },
}


def price_per_1m(
    model: str | None,
    kind: PriceKind,
    *,
    backend: TrainingBackend = "tinker",
) -> float:
    if backend not in ENV_BY_BACKEND:
        raise ValueError(f"unsupported training backend: {backend!r}")
    env_name = ENV_BY_BACKEND[backend][kind]
    if env_name in os.environ:
        return parse_nonnegative_float(os.environ[env_name], env_name)
    if backend == "fireworks":
        raise ValueError(
            f"{env_name} is required for Fireworks serverless training cost accounting"
        )
    normalized = normalize_model_id(model)
    if normalized in DEFAULT_PRICES_PER_1M:
        return DEFAULT_PRICES_PER_1M[normalized][kind]
    return 0.0


def normalize_model_id(model: str | None) -> str:
    if not model:
        return ""
    return model.split(":peft:", 1)[0]


def parse_nonnegative_float(value: str, name: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {value!r}") from exc
    if parsed < 0:
        raise ValueError(f"{name} must be non-negative, got {value!r}")
    return parsed
