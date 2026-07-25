#!/usr/bin/env python3
"""Load RSIBench-Data benchmark profile specs.

The runner keeps benchmark-specific prompt/profile choices in benchmarks/*/spec.json
and passes the resolved Harbor eval settings through the existing train/eval chain.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import Any


DEFAULT_TARGET = "swe-bench-verified"
DEFAULT_HARBOR_DATASET = "swe-bench/swe-bench-verified"
DEFAULT_HARBOR_AGENT = "mini-swe-agent"
DEFAULT_AGENT_CONFIG_PROFILE = "mini_swe_agent"
DEFAULT_INSTRUCTION_PROFILE = "swe_mini_swe_agent"
DEFAULT_DATA_AGENT_PROMPT_PROFILE = "swe_mini_swe_agent"
DEFAULT_N_TASKS = 100
DEFAULT_N_CONCURRENT = 32
DEFAULT_STEP_LIMIT = 200


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--target", default=DEFAULT_TARGET)
    parser.add_argument("--format", choices=("json", "shell"), default="json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        spec = load_benchmark_spec(args.repo_root, args.target)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.format == "shell":
        emit_shell_exports(spec)
    else:
        print(json.dumps(spec, indent=2, sort_keys=True))
    return 0


def load_benchmark_spec(repo_root: Path, target: str) -> dict[str, Any]:
    specs_dir = repo_root / "benchmarks"
    specs: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(specs_dir.glob("*/spec.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: invalid benchmark spec JSON: {exc}") from exc
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: benchmark spec must be a JSON object")
        specs.append((path, raw))

    wanted = normalize_key(target)
    for path, raw in specs:
        normalized = normalize_spec(raw, path)
        aliases = {
            path.parent.name,
            normalized["benchmark_key"],
            normalized["target_benchmark"],
            normalized["benchmark_id"],
            normalized["benchmark_id"].split("@", 1)[0],
            *(str(item) for item in raw.get("aliases", []) if item),
        }
        if wanted in {normalize_key(alias) for alias in aliases if alias}:
            return normalized

    available = ", ".join(
        normalize_spec(raw, path)["target_benchmark"] for path, raw in specs
    )
    raise ValueError(f"unsupported TARGET_BENCHMARK={target!r}; available: {available}")


def normalize_spec(raw: dict[str, Any], path: Path) -> dict[str, Any]:
    official_eval = raw.get("official_eval") if isinstance(raw.get("official_eval"), dict) else {}
    locked = raw.get("locked_interfaces") if isinstance(raw.get("locked_interfaces"), dict) else {}
    harbor = raw.get("harbor") if isinstance(raw.get("harbor"), dict) else {}

    benchmark_id = string_value(raw.get("benchmark_id"), path.parent.name)
    target_benchmark = string_value(
        raw.get("target_benchmark"),
        benchmark_id.split("@", 1)[0] if benchmark_id else path.parent.name,
    )
    benchmark_key = string_value(raw.get("benchmark_key"), path.parent.name)
    display_name = string_value(raw.get("display_name"), string_value(raw.get("name"), target_benchmark))
    harbor_dataset = string_value(
        raw.get("harbor_dataset"),
        string_value(harbor.get("dataset"), DEFAULT_HARBOR_DATASET),
    )
    harbor_agent = string_value(
        raw.get("harbor_agent"),
        string_value(harbor.get("agent"), DEFAULT_HARBOR_AGENT),
    )
    agent_config_profile = string_value(
        raw.get("harbor_agent_config_profile"),
        string_value(harbor.get("agent_config_profile"), DEFAULT_AGENT_CONFIG_PROFILE),
    )
    instruction_profile = string_value(
        raw.get("instruction_profile"),
        DEFAULT_INSTRUCTION_PROFILE,
    )
    data_agent_prompt_profile = string_value(
        raw.get("data_agent_prompt_profile"),
        instruction_profile or DEFAULT_DATA_AGENT_PROMPT_PROFILE,
    )
    workspace_context_path = string_value(
        raw.get("workspace_context_path"),
        f"benchmarks/{path.parent.name}",
    )

    return {
        "spec_path": str(path),
        "benchmark_key": benchmark_key,
        "benchmark_id": benchmark_id,
        "target_benchmark": target_benchmark,
        "display_name": display_name,
        "harbor_dataset": harbor_dataset,
        "harbor_agent": harbor_agent,
        "harbor_agent_config_profile": agent_config_profile,
        "instruction_profile": instruction_profile,
        "data_agent_prompt_profile": data_agent_prompt_profile,
        "workspace_context_path": workspace_context_path,
        "seed_factories": seed_factories_value(raw.get("seed_factories"), "seed_factories"),
        "default_n_tasks": positive_int(
            raw.get("default_n_tasks", official_eval.get("n_tasks")),
            DEFAULT_N_TASKS,
            "default_n_tasks",
        ),
        "default_n_concurrent": positive_int(
            raw.get("default_n_concurrent", official_eval.get("n_concurrent")),
            DEFAULT_N_CONCURRENT,
            "default_n_concurrent",
        ),
        "step_limit": nonnegative_int(
            raw.get("step_limit", official_eval.get("step_limit", locked.get("max_steps"))),
            DEFAULT_STEP_LIMIT,
            "step_limit",
        ),
        "n_attempts": positive_int(
            raw.get("n_attempts", official_eval.get("n_attempts")),
            1,
            "n_attempts",
        ),
    }


def emit_shell_exports(spec: dict[str, Any]) -> None:
    values = {
        "DGB_BENCHMARK_SPEC_PATH": spec["spec_path"],
        "DGB_BENCHMARK_KEY": spec["benchmark_key"],
        "DGB_BENCHMARK_ID": spec["benchmark_id"],
        "DGB_BENCHMARK_TARGET": spec["target_benchmark"],
        "DGB_BENCHMARK_DISPLAY_NAME": spec["display_name"],
        "DGB_BENCHMARK_CONTEXT_PATH": spec["workspace_context_path"],
        "DGB_BENCHMARK_INSTRUCTION_PROFILE": spec["instruction_profile"],
        "DGB_BENCHMARK_DATA_AGENT_PROMPT_PROFILE": spec["data_agent_prompt_profile"],
        "DGB_BENCHMARK_HARBOR_DATASET": spec["harbor_dataset"],
        "DGB_BENCHMARK_HARBOR_AGENT": spec["harbor_agent"],
        "DGB_BENCHMARK_HARBOR_AGENT_CONFIG_PROFILE": spec["harbor_agent_config_profile"],
        "DGB_BENCHMARK_SEED_FACTORIES": ",".join(spec["seed_factories"]),
        "DGB_BENCHMARK_DEFAULT_N_TASKS": spec["default_n_tasks"],
        "DGB_BENCHMARK_DEFAULT_N_CONCURRENT": spec["default_n_concurrent"],
        "DGB_BENCHMARK_STEP_LIMIT": spec["step_limit"],
        "DGB_BENCHMARK_N_ATTEMPTS": spec["n_attempts"],
    }
    for key, value in values.items():
        print(f"export {key}={shlex.quote(str(value))}")


def string_value(value: Any, default: str) -> str:
    return value if isinstance(value, str) and value else default


def seed_factories_value(value: Any, name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    factories: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{name} entries must be non-empty strings")
        factories.append(item.strip())
    if "*" in factories and len(factories) != 1:
        raise ValueError(f"{name} sentinel '*' cannot be combined with other entries")
    return factories


def positive_int(value: Any, default: int, name: str) -> int:
    parsed = nonnegative_int(value, default, name)
    if parsed < 1:
        raise ValueError(f"{name} must be >= 1")
    return parsed


def nonnegative_int(value: Any, default: int, name: str) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < 0:
        raise ValueError(f"{name} must be >= 0")
    return value


def normalize_key(value: str) -> str:
    return value.strip().lower().replace("_", "-")


if __name__ == "__main__":
    raise SystemExit(main())
