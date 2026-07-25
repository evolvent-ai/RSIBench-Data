#!/usr/bin/env python3
"""Prebuild Harbor E2B task templates for a local dataset.

Harbor creates one E2B template alias per task environment. On a cold run,
starting many trials concurrently can therefore trigger many E2B template builds
at once and hit E2B's concurrent-build limit. This script warms those templates
with a bounded concurrency before the real eval run.
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from dataclasses import dataclass
from pathlib import Path

from harbor import EnvironmentType, Task, TrialEnvironmentConfig, TrialPaths
from harbor.environments.e2b import E2BEnvironment


@dataclass(frozen=True)
class PrebuildResult:
    task_name: str
    template_name: str
    status: str
    error: str | None = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        required=True,
        help="Local Harbor dataset directory containing task subdirectories.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=16,
        help="Maximum concurrent E2B template warm-up starts.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Only prebuild the first N tasks; useful for smoke tests.",
    )
    parser.add_argument(
        "--task-name",
        action="append",
        default=None,
        help="Only prebuild a task directory with this name. Can be repeated.",
    )
    parser.add_argument(
        "--force-build",
        action="store_true",
        help="Force rebuilding templates even when an alias appears to exist.",
    )
    return parser.parse_args()


def discover_task_dirs(dataset_dir: Path) -> list[Path]:
    task_dirs = [
        path
        for path in sorted(dataset_dir.expanduser().resolve().iterdir())
        if path.is_dir() and (path / "task.toml").exists()
    ]
    if not task_dirs:
        raise FileNotFoundError(f"no Harbor tasks found in {dataset_dir}")
    return task_dirs


async def prebuild_one(task_dir: Path, semaphore: asyncio.Semaphore, force_build: bool = False) -> PrebuildResult:
    async with semaphore:
        task = Task(task_dir)
        with tempfile.TemporaryDirectory(prefix="dgb-e2b-prebuild-") as tmp:
            trial_paths = TrialPaths(trial_dir=Path(tmp))
            trial_paths.mkdir()
            env = E2BEnvironment(
                environment_dir=task.paths.environment_dir,
                environment_name=task.short_name,
                session_id=f"{task.short_name}__prebuild",
                trial_paths=trial_paths,
                task_env_config=task.config.environment,
                task_env=TrialEnvironmentConfig(type=EnvironmentType.E2B, delete=True),
            )
            template_name = env._template_name
            existed = await env._does_template_exist()
            try:
                await env.start(force_build=force_build)
            except Exception as exc:
                return PrebuildResult(task.short_name, template_name, "failed", repr(exc))
            finally:
                try:
                    await env.stop(delete=True)
                except Exception:
                    pass
            return PrebuildResult(
                task.short_name,
                template_name,
                "already_exists" if existed else "built",
            )


async def run(dataset_dir: Path, concurrency: int, limit: int | None, task_names: list[str] | None = None, force_build: bool = False) -> int:
    if concurrency < 1:
        raise ValueError("--concurrency must be >= 1")

    task_dirs = discover_task_dirs(dataset_dir)
    if task_names:
        wanted = set(task_names)
        task_dirs = [path for path in task_dirs if path.name in wanted]
        missing = sorted(wanted - {path.name for path in task_dirs})
        if missing:
            raise FileNotFoundError(f"requested task names not found: {missing}")
    if limit is not None:
        task_dirs = task_dirs[:limit]

    semaphore = asyncio.Semaphore(concurrency)
    print(
        f"prebuilding {len(task_dirs)} E2B task templates "
        f"from {dataset_dir} with concurrency={concurrency}",
        flush=True,
    )

    tasks = [asyncio.create_task(prebuild_one(task_dir, semaphore, force_build)) for task_dir in task_dirs]
    results: list[PrebuildResult] = []
    for future in asyncio.as_completed(tasks):
        result = await future
        results.append(result)
        if result.status == "failed":
            print(f"[failed] {result.task_name}: {result.error}", flush=True)
        else:
            print(f"[{result.status}] {result.task_name} -> {result.template_name}", flush=True)

    failed = [result for result in results if result.status == "failed"]
    built = sum(result.status == "built" for result in results)
    existing = sum(result.status == "already_exists" for result in results)
    print(
        f"summary: total={len(results)} built={built} "
        f"already_exists={existing} failed={len(failed)}",
        flush=True,
    )
    return 1 if failed else 0


def main() -> int:
    args = parse_args()
    return asyncio.run(run(args.dataset, args.concurrency, args.limit, args.task_name, args.force_build))


if __name__ == "__main__":
    raise SystemExit(main())
