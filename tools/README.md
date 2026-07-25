# Scripts Layout

Top-level entrypoints:

- `runner/run_session.sh`: main budgeted data-agent session.
- `runner/run_official_eval.sh`: runner-side official eval (E2B + Tinker proxy)
  for a submitted Tinker sampler checkpoint.
- `tools/setup_env.sh`, `tools/check_environment.sh`: setup and local checks.

Subdirectories:

- `backend/tinker/`: Tinker LoRA SFT, pricing, cost estimation.
- `backend/e2b_eval/`: E2B eval — tool-call proxy sandbox + Tinker backends + Harbor.
- `runner/lib/`: shared validation, budget, audit, and env-loading helpers.
