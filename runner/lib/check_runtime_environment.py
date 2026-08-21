#!/usr/bin/env python3
"""Fail-fast runtime checks for real training-backend + E2B attempts."""

from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


IMPORTS = [
    ("tinker", "tinker"),
    ("tinker_cookbook", "tinker-cookbook"),
    ("harbor", "harbor"),
    ("e2b", "e2b"),
    ("backend.e2b_eval.e2b_eval", "backend.e2b_eval"),
]

FIREWORKS_RATE_ENVS = (
    "FIREWORKS_SERVERLESS_PREFILL_USD_PER_1M",
    "FIREWORKS_SERVERLESS_SAMPLE_USD_PER_1M",
    "FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-keys",
        action="store_true",
        help="also require the selected backend key, E2B key, and accounting rates",
    )
    parser.add_argument(
        "--training-backend",
        choices=("tinker", "fireworks"),
        default=os.environ.get("TRAINING_BACKEND", "tinker"),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    errors: list[str] = []

    for module, package in IMPORTS:
        try:
            importlib.import_module(module)
        except Exception as exc:
            errors.append(f"import {module!r} failed ({type(exc).__name__}: {exc}); install/check package {package!r}")

    if args.training_backend == "fireworks":
        try:
            importlib.import_module("fireworks.training.sdk")
        except Exception as exc:
            errors.append(
                "import 'fireworks.training.sdk' failed "
                f"({type(exc).__name__}: {exc}); install/check package 'fireworks-ai[training]'"
            )

    if args.require_keys:
        backend_key = "FIREWORKS_API_KEY" if args.training_backend == "fireworks" else "TINKER_API_KEY"
        required = [backend_key, "E2B_API_KEY"]
        if args.training_backend == "fireworks":
            required.extend(FIREWORKS_RATE_ENVS)
        for key in required:
            if not os.environ.get(key):
                errors.append(f"{key} is missing; set it in .env or the process environment")

    if errors:
        print("RSIBench-Data runtime environment check failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        print("Run `bash tools/setup_env.sh`, activate `.venv`, and re-run `bash tools/check_environment.sh`.", file=sys.stderr)
        return 1

    print("RSIBench-Data runtime environment ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
