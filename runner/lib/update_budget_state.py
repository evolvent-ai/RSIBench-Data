#!/usr/bin/env python3
"""Append one attempt result to budget_state.json using backend cost accounting."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-state", required=True)
    parser.add_argument("--attempt-id", required=True)
    parser.add_argument("--attempt-run-id", required=True)
    parser.add_argument("--attempt-dir", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--return-code", type=int, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    state_path = Path(args.budget_state)
    state = read_json(state_path, {})
    attempt_dir = Path(args.attempt_dir)
    run_dir = Path(args.run_dir)
    run_config = read_json(attempt_dir / "run_config.json", {})
    timings = read_json(run_dir / "timings.json", {})
    harbor_result = read_harbor_result(run_dir)
    score = harbor_result["score"]
    cost_detail = estimate_training_cost(run_dir)
    now = int(time.time())
    started_at = int(state.get("started_at", now))
    status = attempt_status(args.return_code, harbor_result)

    iteration = {
        "attempt_id": args.attempt_id,
        "attempt_run_id": args.attempt_run_id,
        "return_code": args.return_code,
        "status": status,
        "run_config": run_config,
        "timings": timings,
        "harbor_score": score,
        "harbor_errors": harbor_result["n_errors"],
        "harbor_result_path": harbor_result["path"],
        "updated_at": now,
    }

    budget = state.get("budget", {})
    uses_generic_fields = "training_cost_budget_usd" in budget
    cost_key = "estimated_training_usd" if uses_generic_fields else "estimated_tinker_usd"
    detail_key = "training_cost_detail" if uses_generic_fields else "tinker_cost_detail"
    used_key = "estimated_training_usd_used" if uses_generic_fields else "estimated_tinker_usd_used"
    remaining_key = "remaining_training_cost_usd" if uses_generic_fields else "remaining_tinker_cost_usd"
    budget_key = "training_cost_budget_usd" if uses_generic_fields else "tinker_cost_budget_usd"
    iteration[cost_key] = cost_detail["estimated_total_usd"]
    iteration[detail_key] = cost_detail

    iterations = [
        item
        for item in state.get("iterations", [])
        if item.get("attempt_id") != args.attempt_id
    ]
    iterations.append(iteration)
    state["iterations"] = iterations
    state[used_key] = sum(
        float(item.get(cost_key, 0.0)) for item in iterations
    )
    state["elapsed_sec"] = max(0, now - started_at)
    wall_budget = int(state.get("budget", {}).get("wall_time_budget_sec", 0))
    cost_budget = float(budget.get(budget_key, 0.0))
    state["remaining_wall_time_sec"] = max(0, wall_budget - state["elapsed_sec"])
    state[remaining_key] = max(0.0, cost_budget - state[used_key])
    recompute_best(state)
    write_json(state_path, state)
    return 0


def estimate_training_cost(run_dir: Path) -> dict[str, Any]:
    train_path = preferred_artifact_path(
        run_dir / "training_metadata.json",
        run_dir / "tinker_train_metadata.json",
    )
    sample_path = preferred_artifact_path(
        run_dir / "training_cost_estimate.json",
        run_dir / "tinker_cost_estimate.json",
    )
    train = read_json(train_path, {})
    sample = read_json(sample_path, {})
    train_tokens = int_or_zero(train.get("processed_train_tokens"))
    train_usd = float_or_zero(train.get("estimated_train_usd"))
    prompt_tokens = int_or_zero(sample.get("prompt_tokens"))
    completion_tokens = int_or_zero(sample.get("completion_tokens"))
    sample_usd = float_or_zero(sample.get("estimated_total_usd"))
    return {
        "train_tokens": train_tokens,
        "estimated_train_usd": train_usd,
        "sample_prompt_tokens": prompt_tokens,
        "sample_completion_tokens": completion_tokens,
        "sample_total_tokens": prompt_tokens + completion_tokens,
        "estimated_sample_usd": sample_usd,
        "estimated_total_usd": train_usd + sample_usd,
        "train_metadata_path": str(train_path),
        "sample_cost_path": str(sample_path),
    }


def estimate_tinker_cost(run_dir: Path) -> dict[str, Any]:
    """Backward-compatible alias for callers using the old helper name."""
    return estimate_training_cost(run_dir)


def preferred_artifact_path(primary: Path, legacy: Path) -> Path:
    if primary.exists() or not legacy.exists():
        return primary
    return legacy


def attempt_status(return_code: int, harbor_result: dict[str, Any]) -> str:
    if return_code != 0:
        return "failed"
    if harbor_result["path"] is None:
        return "failed"
    if harbor_result["score"] is None:
        return "failed"
    return "completed"


def read_harbor_score(run_dir: Path) -> float | None:
    return read_harbor_result(run_dir)["score"]


def read_harbor_result(run_dir: Path) -> dict[str, Any]:
    result_paths = sorted((run_dir / "harbor" / "jobs").glob("*/result.json"))
    for path in reversed(result_paths):
        data = read_json(path, {})
        score = score_from_harbor_result(data)
        n_errors = harbor_error_count(data)
        if score is not None or n_errors is not None:
            return {
                "path": str(path),
                "score": score,
                "n_errors": n_errors,
            }
    return {"path": None, "score": None, "n_errors": None}


def score_from_harbor_result(data: Any) -> float | None:
    if not isinstance(data, dict):
        return None
    direct_score = numeric_score(data)
    if direct_score is not None:
        return direct_score
    stats = data.get("stats")
    if not isinstance(stats, dict):
        return None
    evals = stats.get("evals")
    if not isinstance(evals, dict):
        return None
    for eval_result in evals.values():
        if not isinstance(eval_result, dict):
            continue
        metrics = eval_result.get("metrics")
        if not isinstance(metrics, list):
            continue
        for metric in metrics:
            score = numeric_score(metric)
            if score is not None:
                return score
    return None


def harbor_error_count(data: Any) -> int | None:
    if not isinstance(data, dict):
        return None
    stats = data.get("stats")
    if not isinstance(stats, dict):
        return None
    n_errors = stats.get("n_errors")
    if isinstance(n_errors, bool):
        return None
    if isinstance(n_errors, int):
        return n_errors
    evals = stats.get("evals")
    if not isinstance(evals, dict):
        return None
    total = 0
    saw_count = False
    for eval_result in evals.values():
        if not isinstance(eval_result, dict):
            continue
        value = eval_result.get("n_errors")
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        total += value
        saw_count = True
    return total if saw_count else None


def numeric_score(data: Any) -> float | None:
    if not isinstance(data, dict):
        return None
    for key in ("mean", "score", "resolved_rate"):
        value = data.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return float(value)
    return None


def recompute_best(state: dict[str, Any]) -> None:
    best: dict[str, Any] | None = None
    for item in state.get("iterations", []):
        if not isinstance(item, dict):
            continue
        if item.get("status") != "completed":
            continue
        score = item.get("harbor_score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            continue
        candidate = {
            "attempt_id": item.get("attempt_id"),
            "attempt_run_id": item.get("attempt_run_id"),
            "harbor_score": float(score),
        }
        if best is None or candidate["harbor_score"] > best["harbor_score"]:
            best = candidate
    state["best_attempt"] = best


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def int_or_zero(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return 0


def float_or_zero(value: Any) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


if __name__ == "__main__":
    raise SystemExit(main())
