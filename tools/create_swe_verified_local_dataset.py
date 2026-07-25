#!/usr/bin/env python3
"""Create a local Harbor SWE-bench Verified subset from a fixed HF sample."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from datasets import load_dataset
from harbor.models.task.id import PackageTaskId
from harbor.registry.client.package import PackageDatasetClient
from harbor.tasks.client import TaskClient


HF_DATASET = "SWE-bench/SWE-bench_Verified"
HF_SPLIT = "test"
HARBOR_DATASET = "swe-bench/swe-bench-verified"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--n-tasks", type=int, default=100)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=repo_root() / "artifacts" / "datasets" / "swe_bench_verified_seed23_100",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Remove the output directory before downloading tasks.",
    )
    parser.add_argument("--max-concurrency", type=int, default=8)
    return parser.parse_args()


def sample_instance_ids(*, seed: int, n_tasks: int) -> list[str]:
    dataset = load_dataset(HF_DATASET, split=HF_SPLIT)
    if n_tasks > len(dataset):
        raise ValueError(f"requested {n_tasks} tasks, but {HF_DATASET}/{HF_SPLIT} has {len(dataset)}")
    shuffled = dataset.shuffle(seed=seed).select(range(n_tasks))
    return [str(row["instance_id"]) for row in shuffled]


async def get_harbor_task_ids(instance_ids: list[str]) -> list[PackageTaskId]:
    client = PackageDatasetClient()
    metadata = await client.get_dataset_metadata(HARBOR_DATASET)
    by_name = {task_id.get_name(): task_id for task_id in metadata.task_ids}

    selected: list[PackageTaskId] = []
    missing: list[str] = []
    for instance_id in instance_ids:
        harbor_name = f"swe-bench/{instance_id}"
        task_id = by_name.get(harbor_name)
        if task_id is None:
            missing.append(harbor_name)
        else:
            selected.append(task_id)

    if missing:
        raise ValueError(f"{len(missing)} sampled HF tasks were not found in Harbor: {missing[:5]}")
    return selected


async def create_dataset(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = args.output_dir.expanduser().resolve()
    if args.overwrite and output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    instance_ids = sample_instance_ids(seed=args.seed, n_tasks=args.n_tasks)
    task_ids = await get_harbor_task_ids(instance_ids)

    task_client = TaskClient()
    results_by_task = await task_client._download_package_tasks(
        package_task_ids=task_ids,
        overwrite=args.overwrite,
        output_dir=output_dir,
        export=True,
        max_concurrency=args.max_concurrency,
    )
    downloaded_paths = [results_by_task[task_id].path for task_id in task_ids]

    manifest = {
        "hf_dataset": HF_DATASET,
        "hf_split": HF_SPLIT,
        "harbor_dataset": HARBOR_DATASET,
        "seed": args.seed,
        "n_tasks": args.n_tasks,
        "output_dir": str(output_dir),
        "tasks": [
            {
                "index": i,
                "instance_id": instance_id,
                "harbor_task": task_id.get_name(),
                "ref": task_id.ref,
                "path": str(path),
            }
            for i, (instance_id, task_id, path) in enumerate(
                zip(instance_ids, task_ids, downloaded_paths)
            )
        ],
    }
    (output_dir / "selection_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def main() -> int:
    args = parse_args()
    manifest = asyncio.run(create_dataset(args))
    print(json.dumps({k: manifest[k] for k in ("output_dir", "seed", "n_tasks")}, indent=2))
    print("first_tasks=" + json.dumps([task["instance_id"] for task in manifest["tasks"][:5]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
