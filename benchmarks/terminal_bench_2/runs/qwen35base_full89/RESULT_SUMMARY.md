# Qwen3.5 Base Terminal-Bench 2.0 Eval

- Run dir: `benchmarks/terminal_bench_2/runs/qwen35base_full89`
- Model: `Qwen/Qwen3.5-35B-A3B-Base`
- Dataset: Harbor `terminal-bench/terminal-bench-2` full 89 tasks
- Harbor agent: `terminus-2`
- Harbor concurrency: 32
- Step limit: 200
- Result JSON: `benchmarks/terminal_bench_2/runs/qwen35base_full89/harbor/jobs/qwen35base_full89/result.json`

## Scores
- raw_score: 0.011235955056179775
- completed_score: 0.011235955056179775
- n_total: 89
- n_resolved: 1
- n_model_failed: 88
- n_harbor_errors: 57

The Harbor result schema stores the score under
`stats.evals["terminus-2__Qwen/Qwen3.5-35B-A3B-Base__terminal-bench/terminal-bench-2"].metrics[0].mean`.

## Harbor Errors
- AgentTimeoutError: 56 (make-mips-interpreter__Q66gQQh, circuit-fibsqrt__jLcsnMs, overfull-hbox__nFJVpuC, distribution-search__GcTteyz, protein-assembly__B6aEMvd (+51 more))
- ProtocolError: 1 (filter-js-from-html__B9bnEat)

## Tokens / Cost
- tokens_in: 38429355
- tokens_out: 1233126
- estimated_total_usd: 14.93204994

_Generated at 2026-07-06 13:57:30 CST_
