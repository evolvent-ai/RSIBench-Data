# Fireworks Serverless Training

RSIBench-Data can use Fireworks Serverless Training as the training and
checkpoint-sampling backend while keeping the existing data-agent, Harbor, and
E2B evaluation loop unchanged.

Fireworks exposes a Tinker-compatible training interface. The integration uses
`FiretitanServiceClient` for LoRA training, saves sampler weights after each
attempt, and records the Fireworks training session ID and tokenizer in
`training_metadata.json`. The E2B proxy uses those values to reconnect to the
same session and serve OpenAI-compatible chat completions to Harbor.

The service is currently private preview. Confirm account access and supported
models in the [Fireworks Serverless Training documentation](https://docs.fireworks.ai/fine-tuning/training-api/serverless)
before starting a paid run.

## Configuration

Add the following values to `.env`:

```dotenv
TRAINING_BACKEND=fireworks
FIREWORKS_API_KEY=<your-api-key>
E2B_API_KEY=<your-e2b-key>

# The benchmark/pricing model, provider training resource, and tokenizer must
# describe the same underlying model.
TARGET_MODEL=Qwen/Qwen3.5-9B
TRAINING_MODEL=accounts/fireworks/models/qwen3p5-9b
TRAINING_TOKENIZER_MODEL=Qwen/Qwen3.5-9B

# Optional; this is the default endpoint.
FIREWORKS_SERVERLESS_BASE_URL=https://api.fireworks.ai/training/v1/serverless

# Required for deterministic local budget enforcement. Use the rates that
# apply to your account.
FIREWORKS_SERVERLESS_PREFILL_USD_PER_1M=<rate>
FIREWORKS_SERVERLESS_SAMPLE_USD_PER_1M=<rate>
FIREWORKS_SERVERLESS_TRAIN_USD_PER_1M=<rate>
```

Install and validate the runtime:

```bash
bash tools/setup_env.sh
source .venv/bin/activate
bash tools/check_environment.sh
```

## Run a session

`TRAINING_COST_BUDGET_USD` is provider-neutral. The legacy
`TINKER_COST_BUDGET_USD` variable remains accepted for existing Tinker runs.

```bash
RUN_ID=qwen35-9b-fireworks-001 \
DATA_AGENT_HARNESS=codex \
TRAINING_BACKEND=fireworks \
TRAINING_COST_BUDGET_USD=25 \
TARGET_MODEL=Qwen/Qwen3.5-9B \
TRAINING_MODEL=accounts/fireworks/models/qwen3p5-9b \
TRAINING_TOKENIZER_MODEL=Qwen/Qwen3.5-9B \
TARGET_BENCHMARK=swe-bench-verified \
WALL_TIME_BUDGET_SEC=14400 \
RUN_OFFICIAL_EVAL=1 \
bash runner/run_session.sh
```

Each attempt writes:

- `training_metadata.json`: backend, provider training model, sampler checkpoint,
  session ID, tokenizer, resumable training checkpoint, token usage, and
  estimated training cost.
- `training_cost_estimate.json`: actual Harbor prompt/completion token totals and
  the corresponding sampling-cost estimate.
- `harbor/jobs/*/result.json`: benchmark score and errors.

The sampler checkpoint is not a normal Fireworks deployed-model endpoint. It is
served inside the dedicated E2B proxy with the Fireworks training SDK, using the
recorded `training_session_id`. Direct checkpoint evaluation therefore needs
the metadata values as well as the checkpoint path; the normal session and
official-eval scripts pass them automatically.

## Backend boundary

Changing `TRAINING_BACKEND` affects only training and checkpoint sampling:

1. The data-agent harness produces `train_messages.jsonl` as before.
2. Fireworks performs LoRA SFT and saves sampler weights.
3. The E2B proxy reconnects to that Fireworks training session.
4. Harbor runs the same benchmark tasks against the proxy.
5. RSIBench-Data records scores and enforces the configured provider budget.

Fireworks does not accept a Hugging Face repository ID as the training base
model and does not resolve its tokenizer server-side. Keep `TARGET_MODEL` as
the Hugging Face identifier, set `TRAINING_MODEL` to the corresponding
`accounts/<account>/models/<model>` resource, and set
`TRAINING_TOKENIZER_MODEL` to the Hugging Face tokenizer. A valid training
shape alone is not sufficient for this endpoint: the model also needs an
available shared serverless trainer.

Tinker remains the default, and legacy Tinker artifact and budget-state names
remain readable so existing runs do not need migration.
