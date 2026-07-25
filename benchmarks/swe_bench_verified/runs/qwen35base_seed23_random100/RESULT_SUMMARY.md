# Qwen3.5 Base Local SWE-bench Verified Eval

- Run dir: `benchmarks/swe_bench_verified/runs/qwen35base_seed23_random100`
- Model: `Qwen/Qwen3.5-35B-A3B-Base`
- Dataset: local seed=23 random 100 from `SWE-bench/SWE-bench_Verified`
- Harbor concurrency: 16
- Result JSON: `benchmarks/swe_bench_verified/runs/qwen35base_seed23_random100/harbor/jobs/qwen35base_seed23_random100/result.json`

## Scores
- raw_score: 0.12
- completed_score: 0.12
- n_total: 100
- n_resolved: 12
- n_model_failed: 88
- n_harbor_errors: 0

The Harbor result schema stores the score under
`stats.evals["mini-swe-agent__Qwen/Qwen3.5-35B-A3B-Base__seed23_random_100"].metrics[0].mean`.
`reward_stats.reward["1.0"]` contains 12 resolved trials and
`reward_stats.reward["0.0"]` contains 88 unresolved trials.

## Tokens / Cost
- tokens_in: 43100492
- tokens_out: 4991056
- estimated_total_usd: 0.0

_Generated at 2026-07-01 03:47:51 CST_
