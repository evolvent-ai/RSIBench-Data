#!/usr/bin/env python3
"""Create a local Harbor SWE-bench Multilingual subset from a fixed HF sample."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from datasets import load_dataset
from swebench_multilingual.adapter import SWEBenchMultilingualAdapter


HF_DATASET = "SWE-bench/SWE-bench_Multilingual"
HF_SPLIT = "test"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--n-tasks", type=int, default=100)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=repo_root()
        / "benchmarks"
        / "swe_bench_multilingual"
        / "datasets"
        / "seed23_random_100",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Remove the output directory before generating tasks.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=3000.0,
        help="Agent/verifier timeout seconds written into generated Harbor tasks.",
    )
    return parser.parse_args()


def sample_rows(*, seed: int, n_tasks: int) -> list[dict[str, Any]]:
    dataset = load_dataset(HF_DATASET, split=HF_SPLIT)
    if n_tasks > len(dataset):
        raise ValueError(
            f"requested {n_tasks} tasks, but {HF_DATASET}/{HF_SPLIT} has {len(dataset)}"
        )
    shuffled = dataset.shuffle(seed=seed).select(range(n_tasks))
    return [dict(row) for row in shuffled]


def create_dataset(args: argparse.Namespace) -> dict[str, Any]:
    output_dir = args.output_dir.expanduser().resolve()
    if args.overwrite and output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = sample_rows(seed=args.seed, n_tasks=args.n_tasks)
    instance_ids = [str(row["instance_id"]) for row in rows]

    adapter = SWEBenchMultilingualAdapter(
        output_dir=output_dir,
        task_ids=instance_ids,
        all_tasks=False,
        overwrite=args.overwrite,
        max_timeout_sec=args.timeout,
    )
    generated_paths, failures = adapter.generate_many(instance_ids, overwrite=args.overwrite)
    if failures:
        raise RuntimeError(f"failed to generate {len(failures)} tasks: {failures[:5]}")

    manifest = {
        "hf_dataset": HF_DATASET,
        "hf_split": HF_SPLIT,
        "adapter": "harbor-swebench-multilingual-adapter",
        "seed": args.seed,
        "n_tasks": args.n_tasks,
        "output_dir": str(output_dir),
        "tasks": [
            {
                "index": i,
                "instance_id": instance_id,
                "repo": str(row.get("repo", "")),
                "language": adapter.loader.load(instance_id).language,
                "path": str(path),
            }
            for i, (instance_id, row, path) in enumerate(
                zip(instance_ids, rows, generated_paths)
            )
        ],
    }
    (output_dir / "selection_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def main() -> int:
    args = parse_args()
    manifest = create_dataset(args)
    print(
        json.dumps(
            {k: manifest[k] for k in ("output_dir", "seed", "n_tasks")},
            indent=2,
        )
    )
    print("first_tasks=" + json.dumps([task["instance_id"] for task in manifest["tasks"][:5]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
