#!/usr/bin/env python3
"""Create a local Harbor SWE-bench Pro subset from a fixed HF sample."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from datasets import load_dataset
from harbor.models.job.config import DatasetConfig
from harbor.models.task.id import GitTaskId
from harbor.tasks.client import TaskClient


HF_DATASET = "ScaleAI/SWE-bench_Pro"
HF_SPLIT = "test"
HARBOR_DATASET = "swebenchpro"
HARBOR_DATASET_VERSION = "1.0"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--n-tasks", type=int, default=100)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=repo_root() / "benchmarks" / "swe_bench_pro" / "datasets" / "seed23_random_100",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Remove the output directory before downloading tasks.",
    )
    parser.add_argument("--max-concurrency", type=int, default=8)
    return parser.parse_args()


def sample_rows(*, seed: int, n_tasks: int) -> list[dict[str, Any]]:
    dataset = load_dataset(HF_DATASET, split=HF_SPLIT)
    if n_tasks > len(dataset):
        raise ValueError(f"requested {n_tasks} tasks, but {HF_DATASET}/{HF_SPLIT} has {len(dataset)}")
    shuffled = dataset.shuffle(seed=seed).select(range(n_tasks))
    return [dict(row) for row in shuffled]


async def get_harbor_task_ids(instance_ids: list[str]) -> list[GitTaskId]:
    config = DatasetConfig(name=HARBOR_DATASET, version=HARBOR_DATASET_VERSION)
    task_configs = await config.get_task_configs()
    by_name = {task_config.path.name: task_config for task_config in task_configs if task_config.path is not None}

    selected: list[GitTaskId] = []
    missing: list[str] = []
    for instance_id in instance_ids:
        task_config = by_name.get(instance_id.lower())
        if task_config is None:
            missing.append(instance_id)
        else:
            selected.append(
                GitTaskId(
                    path=task_config.path,
                    git_url=task_config.git_url,
                    git_commit_id=task_config.git_commit_id,
                )
            )

    if missing:
        raise ValueError(f"{len(missing)} sampled HF tasks were not found in Harbor: {missing[:5]}")
    return selected


async def create_dataset(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = args.output_dir.expanduser().resolve()
    if args.overwrite and output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = sample_rows(seed=args.seed, n_tasks=args.n_tasks)
    instance_ids = [str(row["instance_id"]) for row in rows]
    task_ids = await get_harbor_task_ids(instance_ids)

    client = TaskClient()
    result = await client.download_tasks(
        task_ids=task_ids,
        overwrite=args.overwrite,
        output_dir=output_dir,
        export=True,
    )
    downloaded_paths = []
    for i, (task_id, original_path) in enumerate(zip(task_ids, result.paths)):
        short_name = f"swepro_{i:03d}"
        destination = output_dir / short_name
        if destination.exists():
            shutil.rmtree(destination)
        shutil.move(str(original_path), str(destination))
        downloaded_paths.append(destination)

    manifest = {
        "hf_dataset": HF_DATASET,
        "hf_split": HF_SPLIT,
        "harbor_dataset": HARBOR_DATASET,
        "harbor_dataset_version": HARBOR_DATASET_VERSION,
        "seed": args.seed,
        "n_tasks": args.n_tasks,
        "output_dir": str(output_dir),
        "tasks": [
            {
                "index": i,
                "instance_id": instance_id,
                "repo": str(row.get("repo", "")),
                "language": str(row.get("repo_language", "")),
                "harbor_task": task_id.path.name,
                "git_url": task_id.git_url,
                "git_commit_id": task_id.git_commit_id,
                "original_task_dir": task_id.path.name,
                "path": str(path),
            }
            for i, (instance_id, row, task_id, path) in enumerate(
                zip(instance_ids, rows, task_ids, downloaded_paths)
            )
        ],
    }
    (output_dir / "selection_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    args = parse_args()
    manifest = asyncio.run(create_dataset(args))
    print(json.dumps({k: manifest[k] for k in ("output_dir", "seed", "n_tasks")}, indent=2))
    print("first_tasks=" + json.dumps([task["instance_id"] for task in manifest["tasks"][:5]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
