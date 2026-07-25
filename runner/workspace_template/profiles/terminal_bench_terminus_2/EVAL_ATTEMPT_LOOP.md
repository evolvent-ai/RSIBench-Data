# Terminal-Bench Eval and Attempt Loop

Use the available wall-time and Tinker budget for sufficient, purposeful
attempts. Do not finalize after one or a small number of attempts if there is
still enough time and budget for meaningful data improvement, training, or eval.

At the same time, do not spend budget blindly. Every new or changed data batch
should have a clear purpose: fix problems exposed by the previous eval and
trajectories, or reinforce data patterns that worked.

## After Each Eval

After each attempt eval, inspect:

- score / resolved / unresolved changes
- Harbor errors
- context overflow
- submit failures
- token usage
- failed-task trajectories: whether the model inspected files, understood the
  terminal state, chose appropriate tools, recovered from command failures,
  managed dependencies, verified artifacts, avoided destructive edits, and
  submitted too early
- which task families improved and which got worse

The next data generation pass must be targeted by these observations. Adjust
the workflow mix, verification strength, failure-mode coverage, real-command
grounding, trajectory validity, and data pipeline as needed.

Do not just change the random seed or add more homogeneous synthetic terminal
snippets.

## Budget Usage

Prefer using the available budget for sufficient attempts before final submit.
Only finalize early when remaining time or Tinker budget is not enough for a
meaningful attempt, or when another attempt would risk the reliability or
completion of the final official eval.

## Final Submit

Select the most reliable checkpoint and submit it with the command in
`RUN_CONTRACT.md`.

After final submit, an official eval must run on the selected checkpoint. Do not
treat the experiment as complete without an official eval result.
