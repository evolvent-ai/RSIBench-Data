# RSIBench-Data

RSIBench-Data tests whether a data-generation agent can improve a target model
with synthetic benchmark-specific post-training data under a fixed real chain:

```text
data agent
  -> Tinker SFT messages JSONL
  -> Tinker LoRA SFT
  -> Tinker sampler checkpoint
  -> E2B tool-call proxy sandbox
       (tinker:// checkpoints use Tinker chat-completions;
        base models use Tinker SDK SamplingClient)
  -> Harbor benchmark eval in E2B sandboxes
       (SWE-bench Verified uses mini-swe-agent;
        Terminal-Bench 2.0, GPQA Diamond, and AIME use terminus-2)
```

Training and sampling are Tinker (cloud); evaluation runs entirely on E2B cloud
sandboxes through the proxy — no local Docker. See `backend/e2b_eval/`.

`benchmarks/swe_bench_verified/runs/qwen35base_seed23_random100/`
is read-only diagnostic context for the data agent. It is the raw
Qwen3.5-35B-A3B-Base 100-task Harbor run, including per-task results,
mini-swe-agent trajectories, verifier reports, and Tinker usage/cost logs.
Agents may inspect it to understand benchmark distribution, failure modes, and
runtime constraints, but must not copy, transform, filter, distill, or otherwise
derive training records from those benchmark tasks or artifacts. Training data
must be newly synthesized from non-benchmark public sources, not purely invented
from scratch.
This base run is from the same official SWE-bench Verified subset used for
evaluation, so every file under it should be treated as an eval-set artifact.

## Setup

Runtime prerequisites:

- Python 3.12
- Claude Code CLI available as `claude` when `DATA_AGENT_HARNESS=claude-code`
- Codex CLI available as `codex` when `DATA_AGENT_HARNESS=codex`
- Tinker API key with access to `Qwen/Qwen3.5-35B-A3B-Base`
- E2B API key (Pro plan recommended; eval runs in E2B sandboxes)

Install the Claude Code CLI before running with `DATA_AGENT_HARNESS=claude-code`.
Anthropic's native installer is the default path for macOS, Linux, and WSL:

```bash
curl -fsSL https://claude.ai/install.sh | bash
claude --version
```

Alternative official package-manager installs:

```bash
# macOS
brew install --cask claude-code

# Windows
winget install Anthropic.ClaudeCode
```

Install the Codex CLI before running with `DATA_AGENT_HARNESS=codex`. In a
Node/npm environment:

```bash
npm install -g @openai/codex
codex --version
```

For interactive local use, run `claude` once and complete the login flow. For
RSIBench-Data automation, the runner also supports repo-local `.env` LLM API
configuration. The Claude Code harness uses `ANTHROPIC_BASE_URL`,
`ANTHROPIC_API_KEY`, and `ANTHROPIC_MODEL`. The Codex harness uses
`CODEX_BASE_URL`, `CODEX_API_KEY`, and `CODEX_MODEL`.

Install the local Python environment:

```bash
bash tools/setup_env.sh
source .venv/bin/activate
```

Initialize the required read-only seed factory submodules before running an
experiment. The runner exposes only the seed factories listed by the selected
benchmark spec; a spec can opt into all factories with `"seed_factories": ["*"]`.
The data-generation agent must inspect the exposed references when designing
training data:

```bash
git submodule update --init --recursive seed_factories
```

Create `.env` from the example and fill in real secrets:

```bash
cp .env.example .env
```

Required `.env`:

```text
TINKER_API_KEY=...
E2B_API_KEY=...
```

Common optional `.env` fields:

```text
# For DATA_AGENT_HARNESS=claude-code and generated Claude/Anthropic API calls:
ANTHROPIC_BASE_URL=...
ANTHROPIC_API_KEY=...
ANTHROPIC_MODEL=claude-opus-4-8
DATA_AGENT_ROLL_MODEL=claude-opus-4-8

# For DATA_AGENT_HARNESS=codex:
CODEX_BASE_URL=...
CODEX_API_KEY=...
CODEX_MODEL=gpt-5.5
CODEX_RESPONSES_API_VERSION=2025-04-01-preview
```

`ANTHROPIC_MODEL` is used as the default `DATA_AGENT_MODEL` for the Claude Code
orchestrator. `DATA_AGENT_ROLL_MODEL` is the model data-generation scripts
should use when they call Claude/Anthropic APIs directly; if it is unset, the
runner falls back to `ANTHROPIC_MODEL`. When `DATA_AGENT_HARNESS=claude-code`,
`ANTHROPIC_BASE_URL` and `ANTHROPIC_API_KEY` are passed directly to the Claude
subprocess, and `ANTHROPIC_AUTH_TOKEN` is unset for that subprocess. When
`DATA_AGENT_HARNESS=codex`, set `CODEX_BASE_URL`, `CODEX_API_KEY`, and
`CODEX_MODEL=gpt-5.5`; the runner uses a session-local `CODEX_HOME` plus a
custom Codex model provider backed by `CODEX_BASE_URL` and `CODEX_API_KEY`, so it
does not rely on machine-level Codex login state. Runner scripts load `.env` in
override mode, so these `.env` values take precedence over same-named variables
already present in the caller's shell. Set each base URL/API key pair together.
For Claude Code only, you may leave `ANTHROPIC_BASE_URL` and
`ANTHROPIC_API_KEY` unset to use the caller's existing Claude CLI configuration;
Codex runs require `CODEX_BASE_URL` and `CODEX_API_KEY`.

Check the runtime:

```bash
bash tools/check_environment.sh
```

This check imports the real Tinker/E2B/Harbor code path and verifies
`TINKER_API_KEY` plus `E2B_API_KEY` are present. If it fails, rerun
`bash tools/setup_env.sh`, activate `.venv`, and check `.env`.

## Real Budgeted Run

The main entrypoint is:

```bash
RUN_ID=qwen35base-claude-code-sonnet46-001 \
DATA_AGENT_HARNESS=claude-code \
TARGET_MODEL=Qwen/Qwen3.5-35B-A3B-Base \
TARGET_BENCHMARK=swe-bench-verified \
WALL_TIME_BUDGET_SEC=14400 \
TINKER_COST_BUDGET_USD=25 \
RUN_OFFICIAL_EVAL=1 \
bash runner/run_session.sh
```

To run the same RSIBench-Data loop with Codex instead of Claude Code, set the
Codex `.env` fields and switch the harness/model:

Claude Code and Codex use the same generated workspace prompt and instruction
files; the Codex-specific code only changes how that prompt is executed.

```bash
RUN_ID=qwen35base-codex-gpt55-001 \
DATA_AGENT_HARNESS=codex \
TARGET_MODEL=Qwen/Qwen3.5-35B-A3B-Base \
TARGET_BENCHMARK=swe-bench-verified \
WALL_TIME_BUDGET_SEC=14400 \
TINKER_COST_BUDGET_USD=25 \
RUN_OFFICIAL_EVAL=1 \
bash runner/run_session.sh
```

For Claude Code runs, `DATA_AGENT_MODEL` defaults to `ANTHROPIC_MODEL` from
`.env`. For Codex runs, `DATA_AGENT_MODEL` defaults to `CODEX_MODEL`.
`DATA_AGENT_ROLL_MODEL` controls the model that generated data scripts should
use for direct Claude/Anthropic API calls; by default it also comes from `.env`.
`TARGET_BENCHMARK` is resolved through `benchmarks/*/spec.json`. Built-in
profiles currently include `swe-bench-verified`, `swe-bench-multilingual`,
`swe-bench-pro`, `terminal-bench-2`, `gpqa-diamond`, and `aime`; each benchmark
has its own data-agent prompt profile, Harbor eval-agent config, and
seed-factory allowlist. The default profile is `swe-bench-verified`, which keeps the
existing SWE-bench Verified prompt/profile and Harbor `mini-swe-agent` eval
path. The optional
`swe-bench-multilingual` profile uses the same train/eval chain with a fixed
local seed=23 random 100-task subset generated from
`SWE-bench/SWE-bench_Multilingual`:

```bash
python tools/create_swe_multilingual_local_dataset.py \
  --seed 23 \
  --n-tasks 100 \
  --output-dir benchmarks/swe_bench_multilingual/datasets/seed23_random_100 \
  --overwrite
```

Then set `TARGET_BENCHMARK=swe-bench-multilingual` for runs that should evaluate
on that multilingual subset. If `TARGET_BENCHMARK` is omitted, SWE-bench
Verified remains the default.

Set `TARGET_BENCHMARK=gpqa-diamond` for GPQA Diamond runs. That profile uses
the vendored local Harbor dataset
`benchmarks/gpqa_diamond/datasets/seed23_random_100` with the `terminus-2`
agent. Its seed-factory allowlist exposes `seed_factories/synthetic-data-kit`,
Meta Llama's synthetic dataset generation toolkit.

Set `TARGET_BENCHMARK=aime` for AIME runs. That profile uses the vendored local
Harbor dataset `benchmarks/aime/datasets/full_30_2026` with the `terminus-2`
agent. Its seed-factory allowlist also exposes `seed_factories/synthetic-data-kit`.

The runner starts a PostTrainBench-style non-interactive Claude Code session and
uses `DATA_AGENT_REPROMPT=1` by default. If Claude Code exits before submitting
`final_submit.sh <attempt_id>`, the runner calls `claude --continue` while wall
time and Tinker budget remain. Set `DATA_AGENT_REPROMPT=0` only when you
intentionally want a single Claude Code turn.

Evaluation runs on E2B cloud sandboxes, so there is **no local Docker to
prepare**. Make sure `TINKER_API_KEY` and `E2B_API_KEY` are set; each attempt's
eval starts and stops its own E2B sandboxes (a tool-call proxy sandbox +
per-task benchmark sandboxes). The proxy auto-selects its Tinker backend: saved
`tinker://.../sampler_weights/...` checkpoints use Tinker's chat-completions
endpoint, while base model names such as `Qwen/Qwen3.6-35B-A3B` use the Tinker
SDK `SamplingClient`. The first SDK-backed eval automatically builds the fixed
E2B template `rsibench-data-tinker-proxy`; later runs reuse it.

The agent workspace contains:

```text
timer.sh
budget_status.sh
run_attempt.sh <attempt_id>
final_submit.sh <attempt_id>
```

`timer.sh` reports wall-clock budget. `budget_status.sh` reports committed
attempt cost plus any active attempt estimate. Before `run_attempt.sh` starts real
Tinker training, it first runs the same runtime environment check as
`tools/check_environment.sh`; missing Python packages or missing Tinker/E2B keys
fail fast before any training budget is spent. It then writes:

```text
attempts/<attempt_id>/tinker_preflight_estimate.json
```

This file estimates scheduled training tokens and training USD from
`train_messages.jsonl` plus `run_config.json`. Eval sampling USD is measured
during Harbor eval from actual prompt/output tokens.

Each attempt must contain:

```text
attempts/<attempt_id>/train_messages.jsonl
attempts/<attempt_id>/run_config.json   # optional
```

`train_messages.jsonl` is JSONL. Each line is a JSON object with a `messages`
list containing at least one user message and at least one trainable assistant
message. Assistant messages are trainable unless `"loss": false` is set.

Supported `run_config.json` keys:

```json
{
  "train_max_steps": 1,
  "train_max_length": 65536,
  "train_learning_rate": "1e-4",
  "train_batch_size": 1,
  "train_gradient_accumulation_steps": 1,
  "train_weight_decay": 0.0,
  "train_grad_clip_norm": 0.0,
  "train_lora_rank": 8,
  "train_seed": 0,
  "train_max_records": 0,
  "train_on_all_assistant": false,
  "tinker_proxy_max_context_tokens": 65536,
  "tinker_proxy_max_prompt_tokens": 61439,
  "tinker_proxy_max_tokens": 4096,
  "tinker_temperature": 1.0,
  "tinker_top_p": 0.95,
  "tinker_top_k": 20,
  "eval_step_limit": 200,
  "n_concurrent": 32,
  "n_tasks": 100,
  "eval_timeout_sec": 0
}
```

Unknown keys are rejected. The proxy context/decoding settings and
eval step limit above are fixed to match the runner official eval; the validator
rejects different eval hyperparameters. The legacy key `mini_swe_step_limit` is
still accepted as an alias for older SWE runs. Every attempt evaluates the same
official setting. The agent must call
`final_submit.sh <attempt_id>`; runner final eval, if enabled, reuses only that
selected Tinker sampler checkpoint and reruns the same setting.
Harbor task errors or timeouts are recorded as `harbor_errors` and reflected in
the score, but a scored Harbor result remains a completed, submittable attempt.
Claude Code must run attempts in the foreground as
`bash run_attempt.sh <attempt_id>`. Do not background attempts with `nohup`,
`&`, `disown`, `setsid`, watcher scripts, or task/waiter mechanisms; if a
continuation finds an attempt already running, it should wait for that process
to finish rather than launch a duplicate.

Claude Code must also protect final submission near the deadline. Before
starting a new attempt after any completed attempt exists, it should compare the
remaining wall time against the last full attempt runtime plus a 30-minute
submission buffer. If the next attempt is heavier (more train steps, records,
rank, or max length), assume at least two hours unless measured otherwise. In
the final two hours, do not start a heavier or speculative attempt over a
completed best; submit the best completed attempt instead. Under one hour
remaining, immediately run `final_submit.sh <best_attempt_id>` if any completed
attempt exists.

The benchmark spec fixes each official eval shape. For SWE-bench Verified this
is the first 100 tasks in Harbor dataset order by default; for Terminal-Bench
2.0 this is 89 tasks. Attempts always use the current benchmark's configured
`OFFICIAL_EVAL_N_TASKS`, `OFFICIAL_EVAL_N_CONCURRENT`, and
`OFFICIAL_EVAL_STEP_LIMIT`. Official subsets and public base-run artifacts are
analysis-only; they are not training-data sources.

Session artifacts are written under `artifacts/runs/<run_id>/`. Claude Code
stdout/stream JSON is saved as `agent_initial.jsonl` and, when reprompting is
enabled, `agent_continue_<n>.jsonl`. Custom harness runs save
`agent_custom_command.log`. The runner also writes `data_agent_usage.json` with
Claude Code orchestrator token usage and any direct data-generation API usage
reported in `data_agent_api_usage.jsonl`. Harbor also saves the evaluated agent
trajectory under each attempt's Harbor job directory.

If data-generation scripts call Claude/Anthropic APIs, use
`runner.lib.claude_usage_client.create_message`. The wrapper uses
`$DATA_AGENT_ROLL_MODEL` and records one JSON object per response in
`$DATA_AGENT_API_USAGE_LOG` with `model`, `input_tokens`,
`cache_creation_input_tokens`, `cache_read_input_tokens`, and `output_tokens`.
This is recorded for experiment accounting only and does not affect the Tinker
budget.

## Local Checks

Run these before pushing changes:

```bash
bash -n \
  runner/run_session.sh \
  runner/run_official_eval.sh \
  runner/workspace_template/pipeline/run_chain.sh \
  runner/workspace_template/pipeline/train.sh \
  tools/check_environment.sh \
  tools/setup_env.sh

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

## Direct Eval

To evaluate a trained checkpoint directly (outside a budget session):

```bash
set -a; source .env; set +a   # TINKER_API_KEY + E2B_API_KEY
python3 -m backend.e2b_eval \
  --model-path 'tinker://.../sampler_weights/...' \
  --run-dir artifacts/runs/manual-eval \
  --base-model Qwen/Qwen3.5-35B-A3B-Base \
  --harbor-dataset swe-bench/swe-bench-verified \
  --harbor-agent mini-swe-agent \
  --agent-config-profile mini_swe_agent \
  --n-tasks 100 --n-concurrent 32 --step-limit 200
```

For Terminal-Bench 2.0, use `--harbor-dataset terminal-bench/terminal-bench-2`,
`--harbor-agent terminus-2`, `--agent-config-profile terminus_2`, and
`--n-tasks 89`.

For GPQA Diamond, use
`--harbor-dataset benchmarks/gpqa_diamond/datasets/seed23_random_100`,
`--harbor-agent terminus-2`, `--agent-config-profile terminus_2`, and
`--n-tasks 100`.

For AIME, use `--harbor-dataset benchmarks/aime/datasets/full_30_2026`,
`--harbor-agent terminus-2`, `--agent-config-profile terminus_2`,
`--n-tasks 30`, and `--n-attempts 4`.

To evaluate a supported base model directly, pass the base model name as
`--model-path`; the proxy will use the SDK backend:

```bash
set -a; source .env; set +a
python3 -m backend.e2b_eval \
  --model-path Qwen/Qwen3.6-35B-A3B \
  --run-dir artifacts/runs/manual-base-eval \
  --base-model Qwen/Qwen3.6-35B-A3B \
  --n-tasks 50 --n-concurrent 32
```

This starts a tool-call proxy sandbox, runs the eval on E2B, and writes
`harbor/jobs/*/result.json` plus `tinker_cost_estimate.json` under the run dir.
Sampling-cost rates default to `$0.36/M` prefill and `$0.89/M` sample; override
with `TINKER_PROXY_PREFILL_USD_PER_1M` / `TINKER_PROXY_SAMPLE_USD_PER_1M`.

## Layout

```text
runner/workspace_template/pipeline/   Fixed train + E2B eval chain
benchmarks/swe_bench_verified/       Public raw 100-task base Harbor run
docs/tinker_train_eval.md            Tinker train/eval runbook
docs/tinker_cookbook.md              Local Tinker cookbook/API notes for agents
backend/tinker/                      Tinker training + pricing + cost estimate
backend/e2b_eval/                    E2B eval: proxy sandbox + Tinker backends
runner/lib/                         Validation, budget, audit helpers
```
