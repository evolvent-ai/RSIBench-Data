# AIME Data Format

Training data must match the evaluated agent interface. This profile evaluates
AIME with Harbor's `terminus-2` agent through the Tinker proxy.

The task is competition math reasoning, but the action interface is a terminal
session. The assistant should reason, decide on one integer answer, and write
only that integer to `/app/answer.txt`. Match the benchmark interface by using
one integer from 1 to 999 inclusive.

Preferred message structure:

- `system`: `You are a helpful assistant that can interact with a computer.`
- `user`: a self-contained non-AIME math problem with instructions to write the
  final integer answer to `/app/answer.txt`.
- `assistant`: a Terminus-2 JSON response with these fields:
  - `analysis`: mathematical reasoning and answer derivation.
  - `plan`: the next concrete action, usually writing the chosen integer answer.
  - `commands`: a list of command objects. Each command has `keystrokes`, ending
    shell commands with `\n`, and optional `duration`.
  - `task_complete`: `true` only after the answer file has been written.
- `user`: terminal output or confirmation when present.
- The final assistant turn should finish after writing `/app/answer.txt`.

Example assistant shape:

```json
{
  "analysis": "The constraints reduce to a single positive integer solution after checking the divisibility condition; the final value is 123.",
  "plan": "Write the selected integer answer to the answer file.",
  "commands": [
    {"keystrokes": "printf '123\\n' > /app/answer.txt\n", "duration": 0.1}
  ],
  "task_complete": true
}
```

Do not train on AIME benchmark examples. Use only public non-AIME math sources
or generated problems whose provenance and correctness checks are documented.
