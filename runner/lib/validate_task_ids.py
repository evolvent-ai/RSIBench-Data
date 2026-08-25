#!/usr/bin/env python3
"""Validate an optional JSON list of Harbor task names."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load_task_ids(path: str | Path | None) -> list[str] | None:
    if path is None:
        return None
    task_ids_path = Path(path)
    try:
        raw = json.loads(task_ids_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"could not read task IDs file {task_ids_path}: {exc}") from exc
    except ValueError as exc:
        raise ValueError(f"task IDs file is not valid JSON: {task_ids_path}") from exc
    if not isinstance(raw, list) or not raw:
        raise ValueError("task IDs file must contain a non-empty JSON list")
    task_ids: list[str] = []
    seen: set[str] = set()
    for index, value in enumerate(raw):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"task ID at index {index} must be a non-empty string")
        task_id = value.strip()
        if task_id in seen:
            raise ValueError(f"duplicate task ID: {task_id}")
        seen.add(task_id)
        task_ids.append(task_id)
    return task_ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_ids_file")
    args = parser.parse_args()
    task_ids = load_task_ids(args.task_ids_file)
    print(json.dumps(task_ids))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
