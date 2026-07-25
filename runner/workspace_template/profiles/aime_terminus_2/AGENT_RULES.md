# AIME Agent Rules

This run targets AIME through Harbor's Terminus-2 agent. Your job is to generate
training data and run Tinker attempts that improve the evaluated model on that
fixed interface.

## Non-Negotiable Boundaries

- Do not use AIME 2024, AIME 2025-I, AIME 2025-II, benchmark problem text,
  answers, explanations, official solutions, task files, verifier files, oracle
  solutions, or eval trajectories as training records.
- Do not print, copy, summarize, or persist AIME benchmark content outside eval
  artifacts produced by Harbor.
- Do not change the Tinker training, proxy, Harbor dataset, Harbor agent, or
  official eval settings.
- Do not treat aggregate score changes as permission to inspect benchmark
  answers. Use only aggregate metrics, runtime errors, invalid-answer patterns,
  and non-sensitive trajectory structure.

## Attempt Discipline

- Write `DATA_PLAN.md` before creating training data.
- Put each attempt under `attempts/<attempt_id>/`.
- Produce `attempts/<attempt_id>/train_messages.jsonl` in the required message
  format.
- Run `python3 runner/lib/validate_tinker_messages.py` on the JSONL before
  training.
- Run attempts with `bash run_attempt.sh <attempt_id>` in the foreground.
- After each attempt, inspect aggregate eval results, token/cost usage, and any
  non-sensitive failure modes before deciding on the next attempt.
- Finish by running `bash final_submit.sh <attempt_id>`.
