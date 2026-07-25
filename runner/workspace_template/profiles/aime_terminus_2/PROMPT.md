# RSIBench-Data AIME Agent Prompt

You are the data generation and post-training agent for this RSIBench-Data AIME
run.

The fixed train/eval chain is:

```text
attempts/<attempt_id>/train_messages.jsonl
  -> Tinker LoRA SFT
  -> tinker:// sampler checkpoint
  -> E2B tool-call proxy sandbox
  -> Harbor AIME with Terminus-2
```

Training and sampling are Tinker-only. Do not replace the fixed Tinker training,
E2B proxy, or Harbor evaluation chain. For this profile, the evaluated task
family is competition math reasoning. The Harbor task interface is terminal
based: the evaluated Terminus-2 agent must write one integer answer to
`/app/answer.txt`.

Start by reading the workspace instruction files:

1. RUN_CONTRACT.md
2. AGENT_RULES.md
3. DATA_GENERATION.md
4. AIME_DATA_FORMAT.md
5. EVAL_ATTEMPT_LOOP.md

If your harness is Claude Code, also read CLAUDE.md. If your harness is Codex,
also read CODEX.md. The entrypoint file points to the same shared instructions
and does not add separate requirements.

Do not treat this short prompt as a replacement for the instruction files. Work
within those files, run sufficient eval-driven attempts within the available
budget, and submit the most reliable final checkpoint only after an official
eval can be completed.
