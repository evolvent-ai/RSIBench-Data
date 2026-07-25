# Eval Attempt Loop

Use eval feedback to guide attempts without inspecting or reusing AIME benchmark
content.

## Per Attempt

1. Create `attempts/<attempt_id>/DATA_PLAN.md`.
2. Generate `attempts/<attempt_id>/train_messages.jsonl`.
3. Validate the JSONL with `runner/lib/validate_tinker_messages.py`.
4. Add a short provenance and contamination note under the attempt directory.
5. Run `bash run_attempt.sh <attempt_id>` in the foreground.
6. Inspect aggregate score, invalid-answer behavior, timeouts, and cost.

## Interpreting Feedback

- Accuracy is the primary signal.
- Invalid answer files mean the data should reinforce writing exactly one
  integer to `/app/answer.txt`.
- Timeouts or repeated unnecessary commands mean the data should reinforce
  concise reasoning, arithmetic checks, and direct answer-file submission.
- Do not extract or memorize problem text, expected answers, official solutions,
  or verifier details from AIME eval artifacts.

## Final Submit

Select the most reliable checkpoint and submit it with the command in
`RUN_CONTRACT.md`.

After final submit, an official eval must run on the selected checkpoint. Do not
treat the experiment as complete without an official eval result.
