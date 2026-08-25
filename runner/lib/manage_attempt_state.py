#!/usr/bin/env python3
"""Reserve and release concurrent DataGenBench attempt budget state."""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path
from typing import Any

from update_budget_state import locked_budget_state, recompute_budget
from validate_task_ids import load_task_ids


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    reserve = subparsers.add_parser("reserve")
    reserve.add_argument("--budget-state", required=True)
    reserve.add_argument("--attempt-id", required=True)
    reserve.add_argument("--attempt-run-id", required=True)
    reserve.add_argument("--owner-id", required=True)
    reserve.add_argument("--reserved-usd", type=float, required=True)
    reserve.add_argument("--pid", type=int, required=True)
    reserve.add_argument("--task-ids-file")

    release = subparsers.add_parser("release")
    release.add_argument("--budget-state", required=True)
    release.add_argument("--attempt-run-id", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "reserve":
        reserve_attempt(
            Path(args.budget_state),
            attempt_id=args.attempt_id,
            attempt_run_id=args.attempt_run_id,
            owner_id=args.owner_id,
            reserved_usd=args.reserved_usd,
            pid=args.pid,
            task_ids_file=Path(args.task_ids_file) if args.task_ids_file else None,
        )
    else:
        release_attempt(Path(args.budget_state), args.attempt_run_id)
    return 0


def reserve_attempt(
    state_path: Path,
    *,
    attempt_id: str,
    attempt_run_id: str,
    owner_id: str,
    reserved_usd: float,
    pid: int,
    task_ids_file: Path | None = None,
) -> dict[str, Any]:
    if reserved_usd < 0:
        raise ValueError("reserved USD must be non-negative")
    task_ids = load_task_ids(task_ids_file)
    now = int(time.time())
    with locked_budget_state(state_path) as state:
        active_attempts = prune_stale_attempts(state.get("active_attempts", []))
        state["active_attempts"] = active_attempts
        if state.get("attempt_admissions_closed"):
            raise ValueError("new attempts are disabled while the manager is finalizing")
        if any(item.get("owner_id") == owner_id for item in active_attempts):
            raise ValueError(f"owner already has an active attempt: {owner_id}")
        if any(item.get("attempt_id") == attempt_id for item in active_attempts):
            raise ValueError(f"attempt is already active: {attempt_id}")
        recompute_budget(state, now=now)
        remaining = float(state.get("remaining_tinker_cost_usd", 0.0))
        if reserved_usd > remaining:
            raise ValueError(
                f"planned training cost ${reserved_usd:.4f} exceeds unreserved "
                f"Tinker budget ${remaining:.4f}"
            )
        reservation: dict[str, Any] = {
            "attempt_id": attempt_id,
            "attempt_run_id": attempt_run_id,
            "owner_id": owner_id,
            "pid": pid,
            "reserved_tinker_usd": reserved_usd,
            "started_at": now,
            "evaluation_scope": "subset" if task_ids is not None else "full",
        }
        if task_ids is not None:
            reservation["evaluation_task_ids"] = task_ids
            reservation["evaluation_n_tasks"] = len(task_ids)
        active_attempts.append(reservation)
        state["active_attempts"] = active_attempts
        recompute_budget(state, now=now)
        return reservation


def release_attempt(state_path: Path, attempt_run_id: str) -> None:
    with locked_budget_state(state_path) as state:
        state["active_attempts"] = [
            item
            for item in state.get("active_attempts", [])
            if isinstance(item, dict) and item.get("attempt_run_id") != attempt_run_id
        ]
        recompute_budget(state)


def prune_stale_attempts(raw_attempts: Any) -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    if not isinstance(raw_attempts, list):
        return active
    for item in raw_attempts:
        if not isinstance(item, dict):
            continue
        pid = item.get("pid")
        if isinstance(pid, int) and pid > 0 and not process_exists(pid):
            continue
        active.append(item)
    return active


def process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
