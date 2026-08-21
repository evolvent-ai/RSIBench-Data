"""CLI entry: run one E2B Harbor eval and emit budget-compatible files.

    python -m backend.e2b_eval \
        --model-path tinker://.../sampler_weights/... \
        --run-dir artifacts/runs/<run_id> \
        --base-model Qwen/Qwen3.5-35B-A3B-Base \
        --n-tasks 100 --n-concurrent 32

--model-path may be either a saved tinker:// sampler checkpoint or a supported
base model name such as Qwen/Qwen3.6-35B-A3B. The proxy selects the Tinker
backend automatically.

Reads the selected backend key + E2B_API_KEY from the env. Writes, under <run-dir>, the
exact files runner/lib/update_budget_state.py consumes:
  harbor/jobs/<job>/result.json   (Harbor JobResult: score + n_errors)
  tinker_cost_estimate.json        (Tinker eval sampling cost)
  training_cost_estimate.json      (other-provider eval sampling cost)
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument(
        "--training-backend",
        choices=("tinker", "fireworks"),
        default=os.environ.get("TRAINING_BACKEND", "tinker"),
    )
    parser.add_argument("--training-session-id")
    parser.add_argument("--tokenizer-model")
    parser.add_argument(
        "--fireworks-serverless-base-url",
        default=os.environ.get(
            "FIREWORKS_SERVERLESS_BASE_URL",
            "https://api.fireworks.ai/training/v1/serverless",
        ),
    )
    parser.add_argument("--base-model", default="Qwen/Qwen3.5-35B-A3B-Base")
    parser.add_argument("--harbor-dataset", default=DATASET)
    parser.add_argument("--harbor-agent", default=AGENT_NAME)
    parser.add_argument("--agent-config-profile", default=AGENT_CONFIG_PROFILE)
    parser.add_argument("--n-tasks", type=int, default=OFFICIAL_N_TASKS)
    parser.add_argument("--n-concurrent", type=int, default=OFFICIAL_N_CONCURRENT)
    parser.add_argument("--n-attempts", type=int, default=1)
    parser.add_argument("--step-limit", type=int, default=OFFICIAL_STEP_LIMIT)
    args = parser.parse_args()

    api_key_env = "FIREWORKS_API_KEY" if args.training_backend == "fireworks" else "TINKER_API_KEY"
    if not os.environ.get(api_key_env):
        raise SystemExit(f"{api_key_env} is required")
    if not os.environ.get("E2B_API_KEY"):
        raise SystemExit("E2B_API_KEY is required")

    # Resolve all accounting inputs before starting E2B sandboxes or issuing
    # provider sampling calls. Fireworks rates are account-specific and must
    # fail locally rather than after a paid evaluation has completed.
    prefill_usd_per_1m = price_per_1m(
        args.base_model,
        "prefill",
        backend=args.training_backend,
    )
    sample_usd_per_1m = price_per_1m(
        args.base_model,
        "sample",
        backend=args.training_backend,
    )

    run_dir = Path(args.run_dir)
    scores, proxy_url = asyncio.run(
        run_e2b_eval(
            model_path=args.model_path,
            backend_api_key=os.environ[api_key_env],
            jobs_dir=run_dir,
            training_backend=args.training_backend,
            training_session_id=args.training_session_id,
            tokenizer_model=args.tokenizer_model,
            fireworks_serverless_base_url=args.fireworks_serverless_base_url,
            harbor_dataset=args.harbor_dataset,
            harbor_agent=args.harbor_agent,
            agent_config_profile=args.agent_config_profile,
            n_tasks=args.n_tasks,
            n_concurrent=args.n_concurrent,
            n_attempts=args.n_attempts,
            step_limit=args.step_limit,
        )
    )

    # Eval sampling cost: Harbor reports token totals but cost_usd=0 (it doesn't
    # know provider pricing), so price them here with backend/tinker/pricing.py.
    prompt_tokens = int(scores.tokens_in or 0)
    completion_tokens = int(scores.tokens_out or 0)
    prefill_usd = prompt_tokens / 1_000_000 * prefill_usd_per_1m
    sample_usd = completion_tokens / 1_000_000 * sample_usd_per_1m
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
        "n_tasks": args.n_tasks,
        "n_concurrent": args.n_concurrent,
        "n_attempts": args.n_attempts,
        "step_limit": args.step_limit,
    }
    if args.training_backend != "tinker":
        cost["training_backend"] = args.training_backend
    cost_filename = (
        "tinker_cost_estimate.json"
        if args.training_backend == "tinker"
        else "training_cost_estimate.json"
    )
    (run_dir / cost_filename).write_text(
        json.dumps(cost, indent=2), encoding="utf-8"
    )

    print(json.dumps({"scores": scores.to_dict(), "cost": cost}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
