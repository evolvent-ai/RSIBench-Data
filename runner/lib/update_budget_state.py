#!/usr/bin/env python3
"""Append one attempt result to budget_state.json using Tinker cost accounting."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, TextIO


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
    attempt_dir = Path(args.attempt_dir)
    run_dir = Path(args.run_dir)
    run_config = read_json(attempt_dir / "run_config.json", {})
    timings = read_json(run_dir / "timings.json", {})
    harbor_result = read_harbor_result(run_dir)
    score = harbor_result["score"]
    cost_detail = estimate_tinker_cost(run_dir)
    now = int(time.time())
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
        "estimated_tinker_usd": cost_detail["estimated_total_usd"],
        "tinker_cost_detail": cost_detail,
        "updated_at": now,
    }
    task_ids = sample_task_ids(cost_detail)
    if task_ids is not None:
        iteration["evaluation_scope"] = "subset"
        iteration["evaluation_task_ids"] = task_ids
        iteration["evaluation_n_tasks"] = len(task_ids)

    with locked_budget_state(state_path) as state:
        started_at = int(state.get("started_at", now))
        reservation = next(
            (
                item
                for item in state.get("active_attempts", [])
                if isinstance(item, dict)
                and item.get("attempt_run_id") == args.attempt_run_id
            ),
            None,
        )
        if reservation is not None and reservation.get("evaluation_scope") == "subset":
            iteration["evaluation_scope"] = "subset"
            reserved_task_ids = reservation.get("evaluation_task_ids")
            if isinstance(reserved_task_ids, list) and reserved_task_ids:
                iteration["evaluation_task_ids"] = reserved_task_ids
                iteration["evaluation_n_tasks"] = len(reserved_task_ids)
        iterations = [
            item
            for item in state.get("iterations", [])
            if isinstance(item, dict) and item.get("attempt_id") != args.attempt_id
        ]
        iterations.append(iteration)
        state["iterations"] = iterations
        state["active_attempts"] = [
            item
            for item in state.get("active_attempts", [])
            if isinstance(item, dict)
            and item.get("attempt_run_id") != args.attempt_run_id
            and item.get("attempt_id") != args.attempt_id
        ]
        recompute_budget(state, now=now, started_at=started_at)
        recompute_best(state)
    return 0


def estimate_tinker_cost(run_dir: Path) -> dict[str, Any]:
    train = read_json(run_dir / "tinker_train_metadata.json", {})
    sample = read_json(run_dir / "tinker_cost_estimate.json", {})
    train_tokens = int_or_zero(train.get("processed_train_tokens"))
    train_usd = float_or_zero(train.get("estimated_train_usd"))
    prompt_tokens = int_or_zero(sample.get("prompt_tokens"))
    completion_tokens = int_or_zero(sample.get("completion_tokens"))
    sample_usd = float_or_zero(sample.get("estimated_total_usd"))
    detail = {
        "train_tokens": train_tokens,
        "estimated_train_usd": train_usd,
        "sample_prompt_tokens": prompt_tokens,
        "sample_completion_tokens": completion_tokens,
        "sample_total_tokens": prompt_tokens + completion_tokens,
        "estimated_sample_usd": sample_usd,
        "estimated_total_usd": train_usd + sample_usd,
        "train_metadata_path": str(run_dir / "tinker_train_metadata.json"),
        "sample_cost_path": str(run_dir / "tinker_cost_estimate.json"),
    }
    task_ids = sample_task_ids(sample)
    if task_ids is not None:
        detail["task_ids"] = task_ids
    return detail


def sample_task_ids(sample: dict[str, Any]) -> list[str] | None:
    raw = sample.get("task_ids")
    if not isinstance(raw, list):
        return None
    task_ids = [value for value in raw if isinstance(value, str) and value]
    return task_ids or None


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
        if item.get("evaluation_scope") == "subset":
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


def recompute_budget(
    state: dict[str, Any],
    *,
    now: int | None = None,
    started_at: int | None = None,
) -> None:
    now = int(time.time()) if now is None else now
    started_at = int(state.get("started_at", now)) if started_at is None else started_at
    iterations = [item for item in state.get("iterations", []) if isinstance(item, dict)]
    active_attempts = [
        item for item in state.get("active_attempts", []) if isinstance(item, dict)
    ]
    used = sum(float_or_zero(item.get("estimated_tinker_usd")) for item in iterations)
    reserved = sum(float_or_zero(item.get("reserved_tinker_usd")) for item in active_attempts)
    state["estimated_tinker_usd_used"] = used
    state["reserved_tinker_usd"] = reserved
    state["elapsed_sec"] = max(0, now - started_at)
    wall_budget = int(state.get("budget", {}).get("wall_time_budget_sec", 0))
    cost_budget = float(state.get("budget", {}).get("tinker_cost_budget_usd", 0.0))
    state["remaining_wall_time_sec"] = max(0, wall_budget - state["elapsed_sec"])
    state["remaining_tinker_cost_usd"] = max(0.0, cost_budget - used - reserved)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, data: Any) -> None:
    atomic_write_json(path, data)


def budget_lock_path(state_path: Path) -> Path:
    return Path(state_path).with_name("budget_state.lock")


@contextmanager
def file_lock(path: Path) -> Iterator[TextIO]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield handle
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def locked_budget_state(state_path: Path) -> Iterator[dict[str, Any]]:
    state_path = Path(state_path)
    with file_lock(budget_lock_path(state_path)):
        state = read_json(state_path, {})
        if not isinstance(state, dict):
            state = {}
        yield state
        atomic_write_json(state_path, state)


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    fd, raw_tmp_path = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    tmp_path = Path(raw_tmp_path)
    try:
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass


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
