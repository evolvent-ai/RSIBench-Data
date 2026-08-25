#!/usr/bin/env python3
"""Print a human-readable wall-time and Tinker-cost budget summary."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from update_budget_state import estimate_tinker_cost, read_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("budget_state")
    parser.add_argument("--runs-root", help="Optional artifacts/runs directory for active attempt estimates.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    path = Path(args.budget_state)
    state = json.loads(path.read_text(encoding="utf-8"))
    session_dir = session_dir_for_budget_state(path)
    now = int(time.time())
    started_at = int(state.get("started_at", now))
    elapsed = max(0, now - started_at)
    wall_budget = int(state.get("budget", {}).get("wall_time_budget_sec", 0))
    cost_budget = float(state.get("budget", {}).get("tinker_cost_budget_usd", 0.0))
    committed_cost = float(state.get("estimated_tinker_usd_used", 0.0))
    active = active_attempt_estimates(state, Path(args.runs_root)) if args.runs_root else []
    active_cost = sum(item["estimated_tinker_usd"] for item in active)
    effective_cost = committed_cost + active_cost
    remaining_wall = max(0, wall_budget - elapsed)

    print(f"Run: {state.get('run_id')}")
    print(f"Elapsed: {fmt_seconds(elapsed)}")
    print(f"Remaining time: {fmt_seconds(remaining_wall)}")
    print(f"Tinker cost estimate: ${committed_cost:.4f} / ${cost_budget:.4f}")
    if active:
        print(f"Active Tinker estimate: +${active_cost:.4f} (effective used ${effective_cost:.4f})")
        print(f"Remaining Tinker estimate: ${max(0.0, cost_budget - effective_cost):.4f}")
    else:
        print(f"Remaining Tinker estimate: ${float(state.get('remaining_tinker_cost_usd', 0.0)):.4f}")

    best = state.get("best_attempt")
    if best:
        print(
            f"Best attempt: {best.get('attempt_id')} "
            f"score={best.get('harbor_score')} "
            f"run={best.get('attempt_run_id')}"
        )
    final_selection = read_json(session_dir / "agent_workspace" / "final_selection.json", {})
    if isinstance(final_selection, dict) and final_selection.get("selected_attempt_id"):
        print(f"Final selection: {final_selection.get('selected_attempt_id')}")
    official = read_json(session_dir / "official_eval" / "official_eval.json", {})
    if isinstance(official, dict) and official.get("status"):
        print(
            "Official eval: "
            f"status={official.get('status')} "
            f"score={official.get('harbor_score')} "
            f"result={official.get('harbor_result_path')}"
        )

    print()
    print("Recent attempts:")
    for item in state.get("iterations", [])[-5:]:
        scope = item.get("evaluation_scope", "full")
        print(
            f"- {item.get('attempt_id')} status={item.get('status')} "
            f"scope={scope} "
            f"score={item.get('harbor_score')} "
            f"tinker_usd=${float(item.get('estimated_tinker_usd', 0.0)):.4f} "
            f"config={item.get('run_config', {})}"
        )
    if active:
        print()
        print("Active attempts:")
        for item in active:
            print(
                f"- {item['attempt_id']} owner={item.get('owner_id')} "
                f"scope={item.get('evaluation_scope', 'full')} status=running "
                f"tinker_usd~=${item['estimated_tinker_usd']:.4f}"
            )
    return 0


def active_attempt_estimates(state: dict, runs_root: Path) -> list[dict]:
    run_id = state.get("run_id")
    reservations: dict[str, dict] = {}
    for item in state.get("active_attempts", []):
        if not isinstance(item, dict):
            continue
        attempt_run_id = item.get("attempt_run_id")
        if not isinstance(attempt_run_id, str) or not attempt_run_id:
            continue
        reservations[attempt_run_id] = {
            **item,
            "estimated_tinker_usd": float(item.get("reserved_tinker_usd", 0.0)),
        }
    if not isinstance(run_id, str) or not run_id or not runs_root.exists():
        return list(reservations.values())
    completed_run_ids = {
        item.get("attempt_run_id")
        for item in state.get("iterations", [])
        if isinstance(item, dict)
    }
    for timings_path in sorted(runs_root.glob(f"{run_id}-*/timings.json")):
        attempt_run_id = timings_path.parent.name
        if attempt_run_id in completed_run_ids:
            continue
        timings = read_json(timings_path, {})
        if not is_in_flight(timings):
            continue
        cost = estimate_tinker_cost(timings_path.parent)
        attempt_id = attempt_run_id.removeprefix(f"{run_id}-")
        measured = float(cost.get("estimated_total_usd", 0.0))
        existing = reservations.get(attempt_run_id, {})
        reservations[attempt_run_id] = {
            **existing,
            "attempt_id": attempt_id,
            "attempt_run_id": attempt_run_id,
            "estimated_tinker_usd": max(
                measured,
                float(existing.get("estimated_tinker_usd", 0.0)),
            ),
        }
    return sorted(reservations.values(), key=lambda item: str(item.get("attempt_id", "")))

def session_dir_for_budget_state(path: Path) -> Path:
    if path.parent.name == "runner_state":
        return path.parent.parent
    return path.parent


def is_in_flight(timings: object) -> bool:
    if not isinstance(timings, dict):
        return False
    if timings.get("eval_end") is not None:
        return False
    return timings.get("train_start") is not None or timings.get("serve_start") is not None


def fmt_seconds(value: object) -> str:
    try:
        seconds = max(0, int(value))
    except Exception:
        seconds = 0
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


if __name__ == "__main__":
    raise SystemExit(main())
