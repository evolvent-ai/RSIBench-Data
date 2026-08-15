#!/usr/bin/env python3
"""Build a contamination-check reference file from a local benchmark dataset.

RSIBench-Data benchmark profiles store their official eval tasks as Harbor
task directories:

    benchmarks/<benchmark_key>/datasets/<dataset_name>/<task_id>/
        instruction.md      the task statement shown to the evaluated model
        solution/solve.sh   the reference solution
        tests/...           the checker

This tool flattens those directories into the JSON list format consumed by
``contamination_check.py`` (the decon SIMPLE checker vendored from
PostTrainBench): one record per task with ``question`` (instruction.md),
``answer`` (solution/solve.sh), and ``passage`` (tests/*) fields.

Usage:
    python3 build_benchmark_reference.py \
        --dataset-dir benchmarks/aime/datasets/full_30_2026 \
        --output test_data.json

    # Or resolve the dataset from a benchmark spec:
    python3 build_benchmark_reference.py \
        --repo-root /path/to/RSIBench-Data \
        --target-benchmark aime \
        --output test_data.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TEST_FILE_NAMES = ("test.sh", "test_outputs.py", "config.json")


def resolve_dataset_dir(repo_root: Path, target_benchmark: str) -> Path:
    """Resolve the local Harbor dataset directory for a target benchmark."""
    benchmarks_root = repo_root / "benchmarks"
    for spec_path in sorted(benchmarks_root.glob("*/spec.json")):
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        names = {spec.get("target_benchmark"), spec.get("benchmark_key")}
        names.update(spec.get("aliases") or [])
        if target_benchmark not in names:
            continue
        harbor_dataset = spec.get("harbor_dataset") or ""
        dataset_dir = repo_root / harbor_dataset
        if dataset_dir.is_dir():
            return dataset_dir
        raise SystemExit(
            f"benchmark {target_benchmark!r} uses a non-local harbor_dataset "
            f"({harbor_dataset!r}); pass --dataset-dir with a local task-directory copy"
        )
    raise SystemExit(f"no benchmark spec matches target {target_benchmark!r}")


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def build_record(task_dir: Path) -> dict | None:
    question = read_text(task_dir / "instruction.md").strip()
    if not question:
        return None
    record = {"task_id": task_dir.name, "question": question}
    answer = read_text(task_dir / "solution" / "solve.sh").strip()
    if answer:
        record["answer"] = answer
    passage_chunks = []
    tests_dir = task_dir / "tests"
    if tests_dir.is_dir():
        for name in TEST_FILE_NAMES:
            chunk = read_text(tests_dir / name).strip()
            if chunk:
                passage_chunks.append(chunk)
    if passage_chunks:
        record["passage"] = "\n\n".join(passage_chunks)
    return record


def build_reference(dataset_dir: Path) -> list[dict]:
    records = []
    for task_dir in sorted(p for p in dataset_dir.iterdir() if p.is_dir()):
        record = build_record(task_dir)
        if record is not None:
            records.append(record)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset-dir", type=Path, default=None,
                        help="Local Harbor dataset directory (one subdir per task)")
    parser.add_argument("--repo-root", type=Path, default=None,
                        help="RSIBench-Data repo root, used with --target-benchmark")
    parser.add_argument("--target-benchmark", default=None,
                        help="Benchmark name resolved through benchmarks/*/spec.json")
    parser.add_argument("--output", type=Path, required=True,
                        help="Output test_data.json path")
    args = parser.parse_args()

    if args.dataset_dir is not None:
        dataset_dir = args.dataset_dir
    elif args.repo_root is not None and args.target_benchmark:
        dataset_dir = resolve_dataset_dir(args.repo_root.resolve(), args.target_benchmark)
    else:
        parser.error("pass --dataset-dir, or --repo-root with --target-benchmark")
    if not dataset_dir.is_dir():
        raise SystemExit(f"dataset directory not found: {dataset_dir}")

    records = build_reference(dataset_dir)
    if not records:
        raise SystemExit(f"no task records found under {dataset_dir}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} reference records to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
