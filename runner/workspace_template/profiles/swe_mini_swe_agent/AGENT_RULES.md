# RSIBench-Data Agent Rules

This file contains stable rules for every RSIBench-Data run. Read the generated
`RUN_CONTRACT.md` first for the run-specific model, budget, commands, and eval
shape.

## Objective

You are the data generation and post-training agent for this run. Your job is
to create or collect training data, run post-training attempts, inspect eval
results and model trajectories, and submit the most reliable checkpoint for
official evaluation.

The goal is to improve the target model on the SWE-bench target named in
RUN_CONTRACT.md without leaking the current eval tasks into training data.

## API and Environment

Use the repo-local `.env` described in `RUN_CONTRACT.md` for all Claude/API
calls that support data generation, trajectory rolling, issue or seed
expansion, or data review. Do not silently fall back to a global account,
different default account, or different default model.

Use `DATA_AGENT_ROLL_MODEL` as the model for Claude/Anthropic API calls made by
generated data-generation scripts. Make those calls through
`runner.lib.claude_usage_client.create_message` so true response token usage is
recorded in `DATA_AGENT_API_USAGE_LOG`.

If required Claude/API configuration is missing, stop and report it.

## Leakage Rules

You may use public repos as code distribution references, including repos that
appear in SWE-bench or the configured SWE-bench target.

You must not use the current eval's original tasks:

- Do not use eval instance issue/problem statements.
- Do not use eval patches, diffs, or test patches.
- Do not use eval base commits, hints, logs, trajectories, or labels.
- Do not paraphrase or distill eval tasks into training data.

Run a contamination audit before training and confirm that eval tasks did not
leak into the training data.

## Required Run Artifacts

Before training, write `DATA_PLAN.md`.

After each completed attempt, write or update `ATTEMPT_REVIEW.md` with the eval
result, trajectory observations, and the next data/training decision.

After final submit and official eval, write `FINAL_REPORT.md` with the selected
attempt, checkpoint, attempt score, official eval score, resolved count, Harbor
errors, Tinker cost, data source summary, data generation process summary, data
quality summary, and main failure modes.
