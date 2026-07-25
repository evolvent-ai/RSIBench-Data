# Mini-SWE-Agent Data Format

Training data must match the format the model sees in mini-swe-agent eval.

These are serialization and compatibility requirements, not a prescribed
behavior template. Do not force every synthetic trajectory into a single
hand-written solve pattern just because it appears below.

Required message structure:

- `system`: `You are a helpful assistant that can interact with a computer.`
- `user`: mini-swe-agent issue scaffold, including the problem and working
  rules.
- `assistant`: concise reasoning plus one bash tool call, formatted as:

```xml
<tool_call><function=bash><parameter=command>...</parameter></function></tool_call>
```

- `user`: tool output folded into:

```xml
<tool_response>...</tool_response>
```

- Repeat for multiple turns as needed.
- The final assistant action must execute:

```bash
echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT
```
