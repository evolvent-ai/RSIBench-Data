# Qwen3.5-35B-A3B-Base on SWE-bench Pro seed23 random 100

- Benchmark: SWE-bench Pro
- Dataset: `benchmarks/swe_bench_pro/datasets/seed23_random_100`
- Source split: `ScaleAI/SWE-bench_Pro`, `test`, 731 total examples
- Sampling: `seed=23`, random 100, with E2B-prebuild-failing tasks replaced by the next unused seed-23 random candidates
- Model: `Qwen/Qwen3.5-35B-A3B-Base`
- Harbor agent: `mini-swe-agent`
- Agent config profile: `mini_swe_agent`
- Official eval tasks: 100
- Eval concurrency: 32
- Step limit: 200
- Harbor version: 0.17.1 from `harbor-framework/harbor` upstream

## Result

- Score: `0.0`
- Resolved: `0/100`
- Harbor errors: `0`
- Completed trials: `100/100`
- Prompt tokens: `609851`
- Completion tokens: `1241250`
- Estimated eval cost: `$1.32425886`

## Files

- Command: `command.sh`
- Mini SWE config: `mini_config.yaml`
- Harbor aggregate result: `harbor_result.json`
- Tinker/eval cost estimate: `tinker_cost_estimate.json`
- Full Harbor job artifacts: `harbor/`
