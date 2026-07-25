# GPQA Data Format

Training data must match the evaluated agent interface. This profile evaluates
GPQA Diamond with Harbor's `terminus-2` agent through the Tinker proxy.

The task is scientific multiple-choice reasoning, but the action interface is a
terminal session. The assistant should reason, decide on one answer letter, and
write only that letter to `/app/answer.txt`.

Preferred message structure:

- `system`: `You are a helpful assistant that can interact with a computer.`
- `user`: a self-contained non-GPQA scientific multiple-choice question with
  answer choices `(A)` through `(D)` and instructions to write the final answer
  letter to `/app/answer.txt`.
- `assistant`: a Terminus-2 JSON response with these fields:
  - `analysis`: scientific reasoning and answer-choice comparison.
  - `plan`: the next concrete action, usually writing the chosen answer letter.
  - `commands`: a list of command objects. Each command has `keystrokes`, ending
    shell commands with `\n`, and optional `duration`.
  - `task_complete`: `true` only after the answer file has been written.
- `user`: terminal output or confirmation when present.
- The final assistant turn should finish after writing `/app/answer.txt`.

Example assistant shape:

```json
{
  "analysis": "Choice B matches the governing relation after checking the units; the other choices contradict the stated boundary condition.",
  "plan": "Write the selected answer letter to the answer file.",
  "commands": [
    {"keystrokes": "printf 'B\\n' > /app/answer.txt\n", "duration": 0.1}
  ],
  "task_complete": true
}
```

Do not train on GPQA benchmark examples. Use only public non-GPQA scientific
sources or generated problems whose provenance and correctness checks are
documented.
