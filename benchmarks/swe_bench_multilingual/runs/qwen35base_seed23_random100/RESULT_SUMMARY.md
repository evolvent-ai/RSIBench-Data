# Qwen3.5 Base Local SWE-bench Multilingual Eval

- Run dir: `benchmarks/swe_bench_multilingual/runs/qwen35base_seed23_random100`
- Model: `Qwen/Qwen3.5-35B-A3B-Base`
- Dataset: local seed=23 random 100 from `SWE-bench/SWE-bench_Multilingual`
- Harbor concurrency: 32
- Result JSON: `benchmarks/swe_bench_multilingual/runs/qwen35base_seed23_random100/harbor/jobs/qwen35base_seed23_random100/result.json`

## Scores
- raw_score: 0.07
- completed_score: 0.07
- n_total: 100
- n_resolved: 7
- n_model_failed: 93
- n_harbor_errors: 1

The Harbor result schema stores the score under
`stats.evals["mini-swe-agent__Qwen/Qwen3.5-35B-A3B-Base__seed23_random_100"].metrics[0].mean`.
`reward_stats.reward["1.0"]` contains 7 resolved trials and
`reward_stats.reward["0.0"]` contains 93 unresolved trials.

## Harbor Errors
- NonZeroAgentExitCodeError: 1 (redis__redis-11734__mVuoKaX)

## Tokens / Cost
- tokens_in: 32554143
- tokens_out: 4154063
- estimated_total_usd: 15.41660755

_Generated at 2026-07-03 02:07:44 CST_
