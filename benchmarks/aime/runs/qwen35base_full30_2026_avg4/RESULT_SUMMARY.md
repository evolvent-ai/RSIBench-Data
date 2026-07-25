# Qwen3.5 Base AIME 2026 Eval

- Run dir: `benchmarks/aime/runs/qwen35base_full30_2026_avg4`
- Model: `Qwen/Qwen3.5-35B-A3B-Base`
- Dataset: local full 30 tasks from `MathArena/aime_2026`
- Harbor agent: `terminus-2`
- Harbor concurrency: 32
- Attempts per task: 4
- Step limit: 200
- Result JSON: `benchmarks/aime/runs/qwen35base_full30_2026_avg4/harbor/jobs/qwen35base_full30_2026_avg4/result.json`

## Scores
- avg_at_4: 0.3
- raw_score: 0.3
- completed_score: 0.3
- n_total_trials: 120
- n_tasks: 30
- n_attempts: 4
- n_correct_trials: 36
- n_failed_trials: 84
- n_harbor_errors: 70
- pass_at_2: 0.4666666666666667
- pass_at_4: 0.6333333333333333

The Harbor result schema stores the score under
`stats.evals["terminus-2__Qwen/Qwen3.5-35B-A3B-Base__full_30_2026"].metrics[0].mean`.
For this run, Harbor's trial-level mean is equivalent to AIME avg@4 because
every task has exactly 4 attempts: 36 correct trials / 120 total trials = 0.3.
`pass_at_4` is reported separately and means at least one correct attempt per
task across 4 attempts.
`reward_stats.reward["1.0"]` contains 36 correct trials and
`reward_stats.reward["0.0"]` contains 84 incorrect trials.

## Harbor Errors
- AgentTimeoutError: 70

## Tokens / Cost
- tokens_in: 1545523
- tokens_out: 283648
- estimated_total_usd: 0.808835

_Generated at 2026-07-09 20:57:03 CST_
