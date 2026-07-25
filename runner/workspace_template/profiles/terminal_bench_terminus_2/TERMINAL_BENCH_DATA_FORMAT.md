# Terminal-Bench Data Format

Training data must match the evaluated agent interface. This profile evaluates
Terminal-Bench with Harbor's `terminus-2` agent through the Tinker proxy.

These are serialization and compatibility requirements, not a prescribed
behavior template. Do not force every trajectory into a single hand-written
solve pattern.

Preferred message structure:

- `system`: `You are a helpful assistant that can interact with a computer.`
- `user`: a terminal task instruction with concrete working rules and expected
  artifacts, modeled after broad Terminal-Bench workflows rather than SWE issue
  repair.
- `assistant`: a Terminus-2 JSON response with these fields:
  - `analysis`: current terminal state and what has or has not been done.
  - `plan`: the next concrete steps and why they are useful.
  - `commands`: a list of command objects. Each command has `keystrokes`, ending
    shell commands with `\n`, and optional `duration`.
  - `task_complete`: only `true` when the required artifacts are verified.
- `user`: terminal output and current terminal state.
- Repeat for multiple turns as needed, preserving the exact command/output
  relationship.
- The final assistant turn should explicitly finish after verifying the required
  artifacts.

Example assistant shape:

```json
{
  "analysis": "The archive is present but has not been inspected yet.",
  "plan": "List the files, extract the archive, and run the provided checker.",
  "commands": [
    {"keystrokes": "ls -la\n", "duration": 0.1},
    {"keystrokes": "tar -xf task.tar.gz\n", "duration": 1.0}
  ],
  "task_complete": false
}
```

Good records should include state inspection, command execution, output-driven
course correction, and at least one verification step when the task permits it.
The final answer should not rely on hidden verifier knowledge.
