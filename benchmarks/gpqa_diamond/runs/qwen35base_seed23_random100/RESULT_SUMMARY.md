# Qwen3.5 Base GPQA Diamond Eval

- Run dir: `benchmarks/gpqa_diamond/runs/qwen35base_seed23_random100`
- Model: `Qwen/Qwen3.5-35B-A3B-Base`
- Dataset: local seed=23 random 100 from Harbor `gpqa-diamond`
- Harbor agent: `terminus-2`
- Harbor concurrency: 32
- Step limit: 200
- Result JSON: `benchmarks/gpqa_diamond/runs/qwen35base_seed23_random100/harbor/harbor/jobs/harbor/result.json`

## Scores
- raw_score: 0.61
- completed_score: 0.61
- n_total: 100
- n_resolved: 61
- n_model_failed: 39
- n_harbor_errors: 38

The Harbor result schema stores the score under
`stats.evals["terminus-2__Qwen/Qwen3.5-35B-A3B-Base__seed23_random_100"].metrics[0].mean`.
`reward_stats.reward["1.0"]` contains 61 correct trials and
`reward_stats.reward["0.0"]` contains 39 incorrect trials.

## Harbor Errors
- AgentTimeoutError: 38

## Tokens / Cost
- tokens_in: 518242
- tokens_out: 180992
- estimated_total_usd: 0.34764999999999996

_Generated at 2026-07-08 21:38:37 CST_
