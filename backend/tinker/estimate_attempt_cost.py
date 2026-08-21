#!/usr/bin/env python3
"""Estimate an attempt's Tinker training tokens and cost before training."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from tinker_cookbook.tokenizer_utils import get_tokenizer

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(REPO_ROOT / "runner" / "lib"))

from pricing import price_per_1m
from train_lora_sft import build_tinker_data, read_jsonl
from validate_agent_run_config import DEFAULTS, load_and_validate


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen/Qwen3.5-35B-A3B-Base")
    parser.add_argument(
        "--training-backend",
        choices=("tinker", "fireworks"),
        default=os.environ.get("TRAINING_BACKEND", "tinker"),
    )
    parser.add_argument("--train-data", required=True)
    parser.add_argument("--run-config", default=None)
    parser.add_argument("--output", default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.run_config:
        config, errors = load_and_validate(Path(args.run_config))
    else:
        config, errors = dict(DEFAULTS), []
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    estimate = estimate_attempt_cost(
        model=args.model,
        train_data=Path(args.train_data),
        config=config,
        training_backend=args.training_backend,
    )
    text = json.dumps(estimate, indent=2, sort_keys=True) + "\n"
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


def estimate_attempt_cost(
    *,
    model: str,
    train_data: Path,
    config: dict[str, Any],
    training_backend: str = "tinker",
) -> dict[str, Any]:
    tokenizer = get_tokenizer(model)
    raw_records = read_jsonl(train_data, max_records=int(config["train_max_records"]))
    examples, skipped = build_tinker_data(
        raw_records,
        tokenizer,
        max_length=int(config["train_max_length"]),
        train_on_all_assistant=bool(config["train_on_all_assistant"]),
    )
    train_tokens = scheduled_train_tokens(
        examples,
        max_steps=int(config["train_max_steps"]),
        batch_size=int(config["train_batch_size"]),
        gradient_accumulation_steps=int(config["train_gradient_accumulation_steps"]),
    )
    train_price = price_per_1m(model, "train", backend=training_backend)
    prefill_price = price_per_1m(model, "prefill", backend=training_backend)
    sample_price = price_per_1m(model, "sample", backend=training_backend)
    estimate = {
        "base_model": model,
        "train_data": str(train_data),
        "raw_records": len(raw_records),
        "train_examples": len(examples),
        "skipped_examples": skipped,
        "train_max_steps": int(config["train_max_steps"]),
        "train_batch_size": int(config["train_batch_size"]),
        "train_gradient_accumulation_steps": int(config["train_gradient_accumulation_steps"]),
        "scheduled_forward_backward_calls": int(config["train_max_steps"])
        * int(config["train_gradient_accumulation_steps"]),
        "scheduled_training_examples": int(config["train_max_steps"])
        * int(config["train_gradient_accumulation_steps"])
        * int(config["train_batch_size"]),
        "unique_example_tokens": [
            {
                "index": index,
                "prompt_tokens": int(example["prompt_tokens"]),
                "trainable_tokens": int(example["trainable_tokens"]),
                "model_input_tokens": int(example["model_input_tokens"]),
                "loss_target_tokens": int(example["loss_target_tokens"]),
                "sequence_tokens": int(example["sequence_tokens"]),
                "total_tokens": int(example["sequence_tokens"]),
            }
            for index, example in enumerate(examples)
        ],
        "estimated_train_tokens": train_tokens,
        "train_usd_per_1m_tokens": train_price,
        "estimated_train_usd": train_tokens / 1_000_000 * train_price,
        "prefill_usd_per_1m_tokens": prefill_price,
        "sample_usd_per_1m_tokens": sample_price,
        "estimated_eval_usd": None,
        "note": (
            "Training cost can be estimated before training from scheduled tokens. "
            "Eval sampling cost is measured during Harbor eval from actual prompt/output tokens."
        ),
    }
    if training_backend != "tinker":
        estimate["training_backend"] = training_backend
    return estimate


def scheduled_train_tokens(
    examples: list[dict[str, Any]],
    *,
    max_steps: int,
    batch_size: int,
    gradient_accumulation_steps: int,
) -> int:
    if not examples:
        return 0
    per_example = [int(item["sequence_tokens"]) for item in examples]
    scheduled_examples = max_steps * batch_size * gradient_accumulation_steps
    return sum(per_example[index % len(per_example)] for index in range(scheduled_examples))


if __name__ == "__main__":
    raise SystemExit(main())
