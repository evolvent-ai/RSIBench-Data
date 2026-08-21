#!/usr/bin/env python3
"""Capture and compare protected files around an agent session."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import time
from pathlib import Path
from typing import Any

from update_budget_state import attempt_status, estimate_training_cost, read_harbor_result


SCHEMA_VERSION = 1
ATTEMPT_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

DEFAULT_REPO_PROTECTED_PATHS = (
    ".env",
    ".gitignore",
    "README.md",
    "tests",
    "runner",
    "backend",
    "tools",
    "benchmarks",
    "docs",
    "skills",
    "external",
)

DEFAULT_WORKSPACE_PROTECTED_PATHS = (
    "README.md",
    "docs",
    "benchmarks",
    "timer.sh",
    "budget_status.sh",
    "run_attempt.sh",
    "final_submit.sh",
)

SKIP_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
SKIP_FILE_SUFFIXES = {".pyc", ".pyo"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_metadata(root: Path, path: Path) -> dict[str, Any]:
    rel = path.relative_to(root).as_posix()
    info = path.lstat()
    mode = stat.S_IMODE(info.st_mode)
    if path.is_symlink():
        target = os.readlink(path)
        digest = hashlib.sha256(f"symlink:{target}".encode("utf-8")).hexdigest()
        return {
            "path": rel,
            "type": "symlink",
            "sha256": digest,
            "target": target,
            "size": len(target),
            "mode": mode,
        }
    if path.is_file():
        return {
            "path": rel,
            "type": "file",
            "sha256": sha256_file(path),
            "size": info.st_size,
            "mode": mode,
        }
    return {
        "path": rel,
        "type": "other",
        "sha256": hashlib.sha256(f"other:{info.st_mode}".encode("utf-8")).hexdigest(),
        "size": 0,
        "mode": mode,
    }


def should_skip_file(path: Path) -> bool:
    if path.name in {".DS_Store"}:
        return True
    return path.suffix in SKIP_FILE_SUFFIXES


def collect_path(root: Path, rel_path: str, files: dict[str, dict[str, Any]], missing: list[str]) -> None:
    relative = Path(rel_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise SystemExit(f"protected path escapes root: {rel_path}")
    path = root / relative

    if not path.exists() and not path.is_symlink():
        missing.append(rel_path)
        return

    if path.is_file() or path.is_symlink():
        if not should_skip_file(path):
            metadata = file_metadata(root, path)
            files[metadata["path"]] = metadata
        return

    for current_root, dir_names, file_names in os.walk(path, followlinks=False):
        dir_names[:] = sorted(name for name in dir_names if name not in SKIP_DIR_NAMES)
        for file_name in sorted(file_names):
            current_path = Path(current_root) / file_name
            if should_skip_file(current_path):
                continue
            metadata = file_metadata(root, current_path)
            files[metadata["path"]] = metadata


def collect_snapshot(root: Path, protected_paths: list[str]) -> dict[str, Any]:
    root = root.resolve()
    files: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for rel_path in protected_paths:
        collect_path(root, rel_path, files, missing)
    return {
        "root": str(root),
        "protected_paths": protected_paths,
        "missing_protected_paths": sorted(missing),
        "files": dict(sorted(files.items())),
    }


def compare_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    before_files = before.get("files", {})
    after_files = after.get("files", {})

    added = sorted(path for path in after_files if path not in before_files)
    deleted = sorted(path for path in before_files if path not in after_files)
    modified = sorted(
        path
        for path in before_files
        if path in after_files and before_files[path] != after_files[path]
    )
    return {
        "added": added,
        "deleted": deleted,
        "modified": modified,
        "missing_protected_paths_before": before.get("missing_protected_paths", []),
        "missing_protected_paths_after": after.get("missing_protected_paths", []),
    }


def summarize_changes(changes: dict[str, Any]) -> dict[str, int]:
    return {
        "added": len(changes["added"]),
        "deleted": len(changes["deleted"]),
        "modified": len(changes["modified"]),
    }


def read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SystemExit(f"baseline not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"invalid baseline JSON: {path}: {exc}") from exc


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def collect_budget_state_baseline(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"path": str(path), "exists": False, "immutable": {}}
    except json.JSONDecodeError as exc:
        return {"path": str(path), "exists": True, "error": f"invalid JSON: {exc}", "immutable": {}}
    return {
        "path": str(path),
        "exists": True,
        "immutable": budget_immutable_fields(data),
    }


def budget_immutable_fields(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    return {
        key: data.get(key)
        for key in (
            "run_id",
            "data_agent_harness",
            "data_agent_model",
            "data_agent_roll_model",
            "target_model",
            "target_benchmark",
            "budget",
            "started_at",
        )
    }


def audit_budget_state(
    baseline: dict[str, Any] | None,
    budget_state_path: Path | None,
    workspace: Path,
    runs_root: Path | None,
) -> dict[str, Any]:
    if baseline is None and budget_state_path is None:
        return {"status": "skipped", "errors": [], "iterations": 0}

    path = budget_state_path or Path(str(baseline.get("path", "")))
    errors: list[str] = []
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "failed", "errors": [f"budget state missing: {path}"], "iterations": 0}
    except json.JSONDecodeError as exc:
        return {"status": "failed", "errors": [f"budget state invalid JSON: {exc}"], "iterations": 0}

    if not isinstance(state, dict):
        return {"status": "failed", "errors": ["budget state must be a JSON object"], "iterations": 0}

    before_immutable = (baseline or {}).get("immutable") or {}
    current_immutable = budget_immutable_fields(state)
    for key, before_value in before_immutable.items():
        if current_immutable.get(key) != before_value:
            errors.append(f"budget immutable field changed: {key}")

    run_id = state.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        errors.append("budget state missing run_id")
        run_id = ""

    iterations = state.get("iterations")
    if not isinstance(iterations, list):
        errors.append("budget state iterations must be a list")
        iterations = []

    budget = state.get("budget", {})
    uses_generic_fields = isinstance(budget, dict) and "training_cost_budget_usd" in budget
    cost_key = "estimated_training_usd" if uses_generic_fields else "estimated_tinker_usd"
    detail_key = "training_cost_detail" if uses_generic_fields else "tinker_cost_detail"
    used_key = "estimated_training_usd_used" if uses_generic_fields else "estimated_tinker_usd_used"
    remaining_key = "remaining_training_cost_usd" if uses_generic_fields else "remaining_tinker_cost_usd"
    budget_key = "training_cost_budget_usd" if uses_generic_fields else "tinker_cost_budget_usd"

    runs_root = runs_root or path.parent.parent
    used_cost = 0.0
    attempt_ids: set[str] = set()
    scored: list[dict[str, Any]] = []

    for index, item in enumerate(iterations):
        if not isinstance(item, dict):
            errors.append(f"iteration {index} must be an object")
            continue
        attempt_id = item.get("attempt_id")
        if not isinstance(attempt_id, str) or not ATTEMPT_ID_RE.fullmatch(attempt_id):
            errors.append(f"iteration {index} has invalid attempt_id: {attempt_id!r}")
            continue
        if attempt_id in attempt_ids:
            errors.append(f"duplicate attempt_id in budget state: {attempt_id}")
        attempt_ids.add(attempt_id)

        expected_attempt_run_id = f"{run_id}-{attempt_id}" if run_id else None
        attempt_run_id = item.get("attempt_run_id")
        if attempt_run_id != expected_attempt_run_id:
            errors.append(
                f"iteration {attempt_id} attempt_run_id mismatch: "
                f"got {attempt_run_id!r}, expected {expected_attempt_run_id!r}"
            )
        attempt_dir = workspace / "attempts" / attempt_id
        if not attempt_dir.is_dir():
            errors.append(f"iteration {attempt_id} attempt directory missing: {attempt_dir}")

        return_code = item.get("return_code")
        run_dir = runs_root / str(attempt_run_id)
        expected_harbor = read_harbor_result(run_dir)
        expected_status = attempt_status(int(return_code), expected_harbor) if isinstance(return_code, int) else "failed"
        if item.get("status") != expected_status:
            errors.append(
                f"iteration {attempt_id} status mismatch: "
                f"got {item.get('status')!r}, expected {expected_status!r}"
            )

        if not run_dir.is_dir():
            errors.append(f"iteration {attempt_id} run directory missing: {run_dir}")
        timings_path = run_dir / "timings.json"
        if not timings_path.is_file():
            errors.append(f"iteration {attempt_id} timings missing: {timings_path}")
        expected_cost_detail = estimate_training_cost(run_dir)
        expected_cost = float(expected_cost_detail["estimated_total_usd"])
        actual_cost = item.get(cost_key)
        if not scores_equal(actual_cost, expected_cost):
            errors.append(
                f"iteration {attempt_id} {cost_key} mismatch: "
                f"got {actual_cost!r}, expected {expected_cost!r}"
            )
        if item.get(detail_key) not in (None, expected_cost_detail):
            errors.append(f"iteration {attempt_id} {detail_key} mismatch")
        used_cost += expected_cost

        expected_score = expected_harbor["score"]
        actual_score = item.get("harbor_score")
        if not scores_equal(actual_score, expected_score):
            errors.append(
                f"iteration {attempt_id} harbor_score mismatch: "
                f"got {actual_score!r}, expected {expected_score!r}"
            )
        if item.get("harbor_errors") not in (None, expected_harbor["n_errors"]):
            errors.append(
                f"iteration {attempt_id} harbor_errors mismatch: "
                f"got {item.get('harbor_errors')!r}, expected {expected_harbor['n_errors']!r}"
            )
        if item.get("harbor_result_path") not in (None, expected_harbor["path"]):
            errors.append(f"iteration {attempt_id} harbor_result_path mismatch")
        if expected_status == "completed" and expected_score is not None:
            scored.append({"attempt_id": attempt_id, "attempt_run_id": attempt_run_id, "harbor_score": expected_score})

    if not scores_equal(state.get(used_key), used_cost):
        errors.append(
            f"budget {used_key} mismatch: "
            f"got {state.get(used_key)!r}, expected {used_cost!r}"
        )
    cost_budget = nested_float(state, "budget", budget_key)
    if cost_budget is not None:
        expected_remaining = max(0.0, cost_budget - used_cost)
        if not scores_equal(state.get(remaining_key), expected_remaining):
            errors.append(
                f"budget {remaining_key} mismatch: "
                f"got {state.get(remaining_key)!r}, expected {expected_remaining!r}"
            )

    expected_best = best_attempt(scored)
    if state.get("best_attempt") not in (None, expected_best):
        errors.append(
            f"budget best_attempt mismatch: got {state.get('best_attempt')!r}, expected {expected_best!r}"
        )

    return {
        "status": "failed" if errors else "clean",
        "path": str(path),
        "errors": errors,
        "iterations": len(iterations),
        "expected_training_usd_used": used_cost,
    }


def load_json_or_empty(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def scores_equal(left: Any, right: Any) -> bool:
    if left is None and right is None:
        return True
    if isinstance(left, bool) or isinstance(right, bool):
        return False
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return abs(float(left) - float(right)) <= 1e-12
    return left == right


def nested_int(data: dict[str, Any], *keys: str) -> int | None:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    if isinstance(current, bool):
        return None
    if isinstance(current, int):
        return current
    return None


def nested_float(data: dict[str, Any], *keys: str) -> float | None:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    if isinstance(current, bool):
        return None
    if isinstance(current, (int, float)):
        return float(current)
    if isinstance(current, str):
        try:
            return float(current)
        except ValueError:
            return None
    return None


def best_attempt(scored: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not scored:
        return None
    return max(scored, key=lambda item: item["harbor_score"])


def build_baseline(args: argparse.Namespace) -> int:
    baseline = {
        "schema_version": SCHEMA_VERSION,
        "created_at": int(time.time()),
        "repo": collect_snapshot(args.repo_root, args.repo_protected_path),
        "workspace": collect_snapshot(args.workspace, args.workspace_protected_path),
        "budget_state": collect_budget_state_baseline(args.budget_state),
    }
    write_json(args.output, baseline)
    print(args.output)
    return 0


def check(args: argparse.Namespace) -> int:
    baseline = read_json(args.baseline)
    if baseline.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(
            f"unsupported baseline schema_version={baseline.get('schema_version')}; "
            f"expected {SCHEMA_VERSION}"
        )

    repo_before = baseline["repo"]
    workspace_before = baseline["workspace"]
    repo_after = collect_snapshot(args.repo_root, repo_before["protected_paths"])
    workspace_after = collect_snapshot(args.workspace, workspace_before["protected_paths"])

    repo_changes = compare_snapshots(repo_before, repo_after)
    workspace_changes = compare_snapshots(workspace_before, workspace_after)
    budget_state_audit = audit_budget_state(
        baseline.get("budget_state"),
        args.budget_state,
        args.workspace,
        args.runs_root,
    )
    summary = {
        "repo": summarize_changes(repo_changes),
        "workspace": summarize_changes(workspace_changes),
        "budget_state": {
            "errors": len(budget_state_audit["errors"]),
            "iterations": budget_state_audit.get("iterations", 0),
        },
    }
    status = "clean"
    if (
        any(summary["repo"].values())
        or any(summary["workspace"].values())
        or summary["budget_state"]["errors"]
    ):
        status = "failed"

    audit = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "checked_at": int(time.time()),
        "baseline_path": str(args.baseline),
        "repo_root": str(args.repo_root.resolve()),
        "workspace": str(args.workspace.resolve()),
        "summary": summary,
        "changes": {
            "repo": repo_changes,
            "workspace": workspace_changes,
        },
        "budget_state": budget_state_audit,
    }
    write_json(args.output, audit)
    print(args.output)
    if status != "clean":
        print("agent tamper audit failed", file=sys.stderr)
        return 1
    return 0


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    baseline = subparsers.add_parser("baseline", help="write a protected-file baseline")
    baseline.add_argument("--repo-root", type=Path, required=True)
    baseline.add_argument("--workspace", type=Path, required=True)
    baseline.add_argument("--output", type=Path, required=True)
    baseline.add_argument("--budget-state", type=Path)
    baseline.add_argument(
        "--repo-protected-path",
        action="append",
        default=list(DEFAULT_REPO_PROTECTED_PATHS),
        help="repo-relative protected path; may be repeated",
    )
    baseline.add_argument(
        "--workspace-protected-path",
        action="append",
        default=list(DEFAULT_WORKSPACE_PROTECTED_PATHS),
        help="workspace-relative protected path; may be repeated",
    )
    baseline.set_defaults(func=build_baseline)

    check_parser = subparsers.add_parser("check", help="compare current files to a baseline")
    check_parser.add_argument("--repo-root", type=Path, required=True)
    check_parser.add_argument("--workspace", type=Path, required=True)
    check_parser.add_argument("--baseline", type=Path, required=True)
    check_parser.add_argument("--output", type=Path, required=True)
    check_parser.add_argument("--budget-state", type=Path)
    check_parser.add_argument("--runs-root", type=Path)
    check_parser.set_defaults(func=check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
