# Replicating RSIBench-Data

This guide distinguishes three goals that are easy to conflate:

1. **Framework validation** checks that the released code and fixed interfaces work.
2. **One-setting replication** reruns one researcher agent on one benchmark.
3. **Paper replication** reruns the complete 4-agent by 6-benchmark matrix.

The paper is [RSIBench-Data: Benchmarking Data-Centric Research for Recursive
Self-Improvement](https://arxiv.org/abs/2607.25886) (arXiv v1, July 28, 2026).
Record the repository commit for every experiment; this checkout was prepared
from `4c807610243e7b481d382c5ed360c71c79a22f61`.

## What the framework holds fixed

```text
researcher agent
    |
    | proposes train_messages.jsonl + whitelisted run_config.json
    v
validator -> Tinker LoRA SFT from Qwen/Qwen3.5-35B-A3B-Base
    |                         |
    |                         v
    |                  sampler checkpoint
    |                         |
    v                         v
budget/audit state -> OpenAI-compatible proxy -> Harbor agent -> E2B task sandbox
                                                        |
                                                        v
                                        score + trajectory + verifier feedback
                                                        |
                                                        +----> next attempt
```

Only the training data strategy and a bounded set of training hyperparameters
may change. The base model, LoRA implementation, serving path, benchmark split,
Harbor agent, verifier, evaluation parameters, and resource budget are controls.
This is the paper's central experimental design: differences in final performance
are attributable to the researcher agent's data-centric policy rather than a
different training or evaluation stack.

The runner implements the loop in `runner/run_session.sh`. It creates an isolated
agent workspace with four commands:

- `timer.sh`: remaining wall-clock budget
- `budget_status.sh`: committed and estimated Tinker cost
- `run_attempt.sh <id>`: validate, train, and evaluate a candidate
- `final_submit.sh <id>`: select a completed checkpoint for official evaluation

An attempt supplies `attempts/<id>/train_messages.jsonl` and optionally
`run_config.json`. Every attempt starts LoRA SFT from the same base model; attempts
do not continue training from each other. Feedback changes the next dataset, not
the fixed outer pipeline.

## Critical data boundary

Evaluation tasks and their trajectories may be inspected only where a profile
explicitly exposes them as diagnostic context. They must never be copied,
transformed, distilled, filtered, or otherwise used as training records. Training
data must be newly synthesized from the benchmark profile's allowed public seed
repositories or other permitted non-benchmark sources. Preserving this boundary
is necessary for a meaningful replication.

## 1. Validate the released framework locally

Requirements: macOS or Linux, Python 3.12, Git, and one supported researcher
harness (`codex`, `claude`, or `kimi`). Local Docker is not needed for standard
evaluation because task execution happens in E2B.

```bash
git submodule update --init --recursive seed_factories
bash tools/setup_env.sh
source .venv/bin/activate
python -m unittest discover -s tests -v
```

Copy `.env.example` to `.env` and fill in secrets. At minimum, paid training and
evaluation need `TINKER_API_KEY` and `E2B_API_KEY`. A complete autonomous session
also needs credentials for the researcher harness and for the fixed external
rollout model (`DATA_AGENT_ROLL_*`). Do not commit `.env`.

```bash
cp .env.example .env
bash tools/check_environment.sh
```

The environment check intentionally fails until real API keys are present.

## 2. Run the cheapest end-to-end smoke test

This exercises Tinker sampling plus the E2B/Harbor evaluation path on one task.
It incurs usage charges but does not train a LoRA or test the researcher loop.

```bash
set -a
source .env
set +a
python -m backend.e2b_eval \
  --model-path Qwen/Qwen3.5-35B-A3B-Base \
  --run-dir artifacts/runs/smoke-base-qwen35 \
  --base-model Qwen/Qwen3.5-35B-A3B-Base \
  --n-tasks 1 \
  --n-concurrent 1
```

Success produces `harbor/jobs/*/result.json` and
`tinker_cost_estimate.json` under the smoke-test run directory. Inspect those
before increasing task count or launching training.

## 3. Replicate one experimental setting

AIME is a compact first setting (30 tasks), although the official protocol uses
four attempts per problem. For a paper-faithful run, use the paper's nominal
16-hour and $500 Tinker budgets, Qwen/Qwen3.5-35B-A3B-Base, Claude Opus 4.8 as the
external rollout model, and one of the exact researcher agents reported in the
paper.

```bash
RUN_ID=aime-codex-sol-replication-001 \
DATA_AGENT_HARNESS=codex \
TARGET_MODEL=Qwen/Qwen3.5-35B-A3B-Base \
TARGET_BENCHMARK=aime \
WALL_TIME_BUDGET_SEC=57600 \
TINKER_COST_BUDGET_USD=500 \
RUN_OFFICIAL_EVAL=1 \
bash runner/run_session.sh
```

The exact paper agent name was `gpt-5.6-sol` at max reasoning effort. Set
`CODEX_MODEL` and endpoint settings in `.env` to a currently available endpoint
that actually serves that model. Substituting another model is a useful extension,
but it is not an exact replication. Provider availability and model aliases can
change, so record the resolved model/version and API configuration in run notes.

A completed run must contain:

- `artifacts/runs/<RUN_ID>/agent_workspace/final_selection.json`
- `artifacts/runs/<RUN_ID>/official_eval/official_eval.json` with status `completed`
- `artifacts/runs/<RUN_ID>/official_eval/harbor/jobs/*/result.json`

Also retain the generated prompt, budget state, attempt datasets/configs, Tinker
estimates, model-usage logs, Harbor trajectories, verifier outputs, and tamper
audit. These artifacts are needed to reproduce both the score and the paper's
trajectory analysis.

## 4. Replicate the full paper matrix

Run each combination independently:

| Researcher harness | Researcher model | Effort |
|---|---|---|
| Claude Code | Opus 4.8 | high |
| Claude Code | Sonnet 5 | high |
| Codex | gpt-5.6-sol | max |
| Codex | gpt-5.6-terra | max |

Benchmarks are `swe-bench-verified`, `swe-bench-multilingual`, `swe-bench-pro`,
`terminal-bench-2`, `gpqa-diamond`, and `aime`. Use a fresh `RUN_ID`, the same
16-hour/$500 budget, the profile-defined official task count and concurrency, and
`RUN_OFFICIAL_EVAL=1` for all 24 cells. The paper fixes Claude Opus 4.8 as the
external rollout model across all cells.

This is a large paid experiment: the nominal ceiling is 384 researcher-hours and
$12,000 of Tinker budget before researcher-model and E2B charges. Actual paper
runs often stopped below the ceiling, but budgeting for only the observed totals
would change the search constraint.

## Measurements to compare

For each cell report:

- official benchmark-native score and improvement over the unadapted base model
- first valid, best observed, final attempted, and selected checkpoint scores
- whether any later attempt improves on the first valid attempt
- whether search continues after its peak and then regresses
- wall time, training/sampling cost, number of attempts, and error counts
- qualitative evidence for hypothesis quality, validation-grounded supervision,
  behavior alignment, and preservation of strong checkpoints

The headline aggregate checks are 14/24 settings improving over their first valid
attempt (58.33%), and—among 23 searches continuing after a peak—18 ending below
the peak and 5 merely returning to it. Matching an aggregate without matching the
per-cell scores, model versions, splits, and artifacts is not a faithful result.

## Common failure modes

- Treating the README's 4-hour/$25 example as the paper protocol.
- Running with `RUN_OFFICIAL_EVAL=0`; that selects a checkpoint but does not
  complete a paper-comparable evaluation.
- Using evaluation artifacts as supervision, contaminating the experiment.
- Changing locked decoding, context, step-limit, task-count, or verifier settings.
- Comparing model aliases without recording the resolved provider version.
- Starting speculative attempts near the deadline and failing to submit the best
  completed checkpoint.
- Assuming the latest attempt is best; non-monotonic search is a main paper result.
