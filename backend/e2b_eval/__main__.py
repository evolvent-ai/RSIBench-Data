"""CLI entry: run one E2B Harbor eval and emit budget-compatible files.

    python -m backend.e2b_eval \
        --model-path tinker://.../sampler_weights/... \
        --run-dir artifacts/runs/<run_id> \
        --base-model Qwen/Qwen3.5-35B-A3B-Base \
        --n-tasks 100 --n-concurrent 32

--model-path may be either a saved tinker:// sampler checkpoint or a supported
base model name such as Qwen/Qwen3.6-35B-A3B. The proxy selects the Tinker
backend automatically.

Reads TINKER_API_KEY + E2B_API_KEY from the env. Writes, under <run-dir>, the
exact files runner/lib/update_budget_state.py consumes:
  harbor/jobs/<job>/result.json   (Harbor JobResult: score + n_errors)
  tinker_cost_estimate.json        (eval sampling cost from token totals x pricing)
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from backend.e2b_eval.e2b_eval import (
    AGENT_CONFIG_PROFILE,
    AGENT_NAME,
    DATASET,
    OFFICIAL_N_CONCURRENT,
    OFFICIAL_STEP_LIMIT,
    OFFICIAL_N_TASKS,
    run_e2b_eval,
)
from backend.tinker.pricing import price_per_1m
from runner.lib.validate_task_ids import load_task_ids


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--base-model", default="Qwen/Qwen3.5-35B-A3B-Base")
    parser.add_argument("--harbor-dataset", default=DATASET)
    parser.add_argument("--harbor-agent", default=AGENT_NAME)
    parser.add_argument("--agent-config-profile", default=AGENT_CONFIG_PROFILE)
    parser.add_argument("--n-tasks", type=int, default=OFFICIAL_N_TASKS)
    parser.add_argument("--n-concurrent", type=int, default=OFFICIAL_N_CONCURRENT)
    parser.add_argument("--n-attempts", type=int, default=1)
    parser.add_argument(
        "--infra-retries",
        type=int,
        default=0,
        help="retry only allowlisted Harbor/E2B infrastructure exceptions",
    )
    parser.add_argument("--step-limit", type=int, default=OFFICIAL_STEP_LIMIT)
    parser.add_argument(
        "--task-ids-file",
        help="optional JSON list of Harbor task names to evaluate instead of the full dataset",
    )
    args = parser.parse_args()

    if args.infra_retries < 0:
        parser.error("--infra-retries must be non-negative")

    if not os.environ.get("TINKER_API_KEY"):
        raise SystemExit("TINKER_API_KEY is required")
    if not os.environ.get("E2B_API_KEY"):
        raise SystemExit("E2B_API_KEY is required")

    try:
        task_ids = load_task_ids(args.task_ids_file)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    run_dir = Path(args.run_dir)
    scores, proxy_url = asyncio.run(
        run_e2b_eval(
            model_path=args.model_path,
            tinker_api_key=os.environ["TINKER_API_KEY"],
            jobs_dir=run_dir,
            harbor_dataset=args.harbor_dataset,
            harbor_agent=args.harbor_agent,
            agent_config_profile=args.agent_config_profile,
            n_tasks=args.n_tasks,
            n_concurrent=args.n_concurrent,
            n_attempts=args.n_attempts,
            infra_retries=args.infra_retries,
            step_limit=args.step_limit,
            task_ids=task_ids,
        )
    )

    # Eval sampling cost: Harbor reports token totals but cost_usd=0 (it doesn't
    # know tinker pricing), so price them here with backend/tinker/pricing.py.
    prompt_tokens = int(scores.tokens_in or 0)
    completion_tokens = int(scores.tokens_out or 0)
    prefill_usd = prompt_tokens / 1_000_000 * price_per_1m(args.base_model, "prefill")
    sample_usd = completion_tokens / 1_000_000 * price_per_1m(args.base_model, "sample")
    effective_n_tasks = len(task_ids) if task_ids is not None else args.n_tasks
    cost = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_prefill_usd": prefill_usd,
        "estimated_sample_usd": sample_usd,
        "estimated_total_usd": prefill_usd + sample_usd,
        "pricing_model": args.base_model,
        "proxy_url": proxy_url,
        "harbor_dataset": args.harbor_dataset,
        "harbor_agent": args.harbor_agent,
        "agent_config_profile": args.agent_config_profile,
        "n_tasks": effective_n_tasks,
        "n_concurrent": args.n_concurrent,
        "n_attempts": args.n_attempts,
        "infra_retries": args.infra_retries,
        "step_limit": args.step_limit,
    }
    if task_ids is not None:
        cost["task_ids"] = task_ids
    (run_dir / "tinker_cost_estimate.json").write_text(
        json.dumps(cost, indent=2), encoding="utf-8"
    )

    print(json.dumps({"scores": scores.to_dict(), "cost": cost}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
