#!/usr/bin/env python3
"""Validate and write/read a final attempt selection."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any


ATTEMPT_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-state", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--attempt-id", help="Attempt id to validate and submit.")
    parser.add_argument("--selection", help="Existing final_selection.json to validate and read.")
    parser.add_argument("--output", help="Path to write final_selection.json.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    budget_state = Path(args.budget_state)
    workspace = Path(args.workspace)

    if args.attempt_id and args.selection:
        print("use either --attempt-id or --selection, not both", file=sys.stderr)
        return 2
    if not args.attempt_id and not args.selection:
        print("one of --attempt-id or --selection is required", file=sys.stderr)
        return 2
    if args.output and args.selection:
        print("--output is only valid with --attempt-id", file=sys.stderr)
        return 2

    if args.selection:
        selection = read_json(Path(args.selection))
        attempt_id = selection.get("selected_attempt_id")
        if not isinstance(attempt_id, str):
            print("selected_attempt_id missing from final selection", file=sys.stderr)
            return 1
    else:
        attempt_id = args.attempt_id

    try:
        iteration = validate_attempt_selection(workspace, budget_state, attempt_id)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.output:
        attempt_run_id = iteration.get("attempt_run_id")
        data = {
            "selected_attempt_id": attempt_id,
            "selected_attempt_run_id": attempt_run_id,
            "submitted_at": int(time.time()),
        }
        output = Path(args.output)
        output.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(output)
    else:
        print(attempt_id)
    return 0


def validate_attempt_selection(workspace: Path, budget_state: Path, attempt_id: str | None) -> dict[str, Any]:
    if not isinstance(attempt_id, str) or not attempt_id:
        raise ValueError("attempt_id is required")
    if not ATTEMPT_ID_RE.fullmatch(attempt_id):
        raise ValueError("attempt_id may only contain letters, numbers, underscore, dash, and dot")

    attempt_dir = workspace / "attempts" / attempt_id
    if not attempt_dir.is_dir():
        raise ValueError(f"unknown attempt: {attempt_id}")

    state = read_json(budget_state)
    iterations = state.get("iterations")
    if not isinstance(iterations, list):
        raise ValueError(f"budget state has no iterations: {budget_state}")

    matches = [
        item
        for item in iterations
        if isinstance(item, dict) and item.get("attempt_id") == attempt_id
    ]
    if not matches:
        raise ValueError(f"attempt was not run through run_attempt.sh: {attempt_id}")

    iteration = matches[-1]
    if iteration.get("status") != "completed" or iteration.get("return_code") != 0:
        status = iteration.get("status")
        return_code = iteration.get("return_code")
        raise ValueError(
            f"attempt did not complete successfully: {attempt_id} "
            f"status={status} return_code={return_code}"
        )
    if iteration.get("evaluation_scope") == "subset":
        raise ValueError(
            f"diagnostic subset attempt cannot be submitted as final: {attempt_id}"
        )
    attempt_run_id = iteration.get("attempt_run_id")
    if not isinstance(attempt_run_id, str) or not attempt_run_id:
        raise ValueError(f"completed attempt is missing attempt_run_id: {attempt_id}")
    return iteration


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON file: {path}: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
