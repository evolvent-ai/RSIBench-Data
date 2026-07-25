#!/usr/bin/env python3
"""Fail-fast runtime checks for real Tinker + E2B attempts."""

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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-keys",
        action="store_true",
        help="also require TINKER_API_KEY and E2B_API_KEY in the environment",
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

    if args.require_keys:
        for key in ("TINKER_API_KEY", "E2B_API_KEY"):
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
