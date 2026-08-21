# Fixed Pipeline (train + E2B eval)

This directory is a runner-owned reference. Data agents should not edit it
during a benchmark run.

The chain is:

```text
train_messages.jsonl
  -> selected training backend LoRA SFT (train.sh)
  -> sampler checkpoint
  -> E2B eval (python -m backend.e2b_eval):
       a training proxy in its own E2B sandbox (get_host public URL)
       + backend selected by TRAINING_BACKEND
       + Harbor benchmark task sandboxes selected by the benchmark spec
  -> harbor result.json under <run>/harbor/jobs + sampling cost in
     <run>/tinker_cost_estimate.json (Tinker) or
     <run>/training_cost_estimate.json (other providers)
```

Files:

- `train.sh` calls `backend/tinker/train_lora_sft.py`.
- `run_chain.sh` runs `train.sh`, then `python -m backend.e2b_eval` for eval,
  and records `timings.json`.

There is **no local Docker and no local proxy**. The E2B eval owns its proxy
sandbox lifecycle (start, get_host, persist, kill); see `backend/e2b_eval/`.

Attempt eval and runner final eval use the same fixed eval hyperparameters for
the selected benchmark:

```text
max_tokens=4096
temperature=1.0
top_p=0.95
top_k=20
max_context_tokens=65536
max_prompt_tokens=61439
eval_step_limit=200
n_tasks=<benchmark spec default>
n_concurrent=<benchmark spec default>
```

Data agents should treat the benchmark spec's official eval shape as the only
eval shape and must not change these fixed settings; the validator rejects
different values.
