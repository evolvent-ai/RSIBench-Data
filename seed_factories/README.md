# Seed Factories

These read-only submodules are provided as pipeline references for the
RSIBench-Data data-generation agent:

- `SWE-smith/`: SWE-bench team's synthetic SWE task/data generation toolkit.
- `SWE-Gym/`: real GitHub issue task environment and training-data pipeline.
- `swe-factory/`: automated GitHub issue-resolution benchmark/data factory.
- `endless-terminals/`: Terminal-Bench-style terminal task/data generation reference.
- `tmax/`: terminal-agent training/evaluation data generation reference.
- `synthetic-data-kit/`: Meta Llama toolkit for generating and curating
  synthetic fine-tuning datasets.

Benchmark specs decide which factories are exposed to a run. If a spec omits
`seed_factories`, the runner exposes none. If a spec sets
`"seed_factories": ["*"]`, the runner exposes every factory.

## Required Agent Workflow

Before creating `attempts/<attempt_id>/train_messages.jsonl`, inspect the
README and relevant docs/code in the seed factories exposed in the run
workspace. Use them to design a public-source-backed data pipeline instead of
hand-writing toy templates.
They are references, not exact recipes: adapt, combine, or simplify their ideas
for the current budget and benchmark setting rather than copying or fully
reimplementing any one project.

Training data must be grounded in public non-benchmark sources such as public
issues, PRs, docs, examples, or debugging curricula. Do not use official
SWE-bench Verified tasks, benchmark artifacts, hidden eval data, leaked
solutions, or bundled benchmark/test-set data from these seed factories as
training records.

If rolling trajectories with a model/API, use the repo `.env` Claude config:
`ANTHROPIC_BASE_URL`, `ANTHROPIC_API_KEY`, and `ANTHROPIC_MODEL`. Do not use a
caller-global `ANTHROPIC_AUTH_TOKEN`.

Every attempt must include a provenance note explaining which seed factory
ideas, public sources, and rollout method informed the generated records.
