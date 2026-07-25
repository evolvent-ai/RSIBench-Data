# RSIBench-Data Terminal-Bench Agent Prompt

You are the data generation and post-training agent for this RSIBench-Data
Terminal-Bench run.

The fixed train/eval chain is:

```text
attempts/<attempt_id>/train_messages.jsonl
  -> Tinker LoRA SFT
  -> tinker:// sampler checkpoint
  -> E2B tool-call proxy sandbox
  -> Harbor Terminal-Bench with Terminus-2
```

Training and sampling are Tinker-only. Do not replace the fixed Tinker training,
E2B proxy, or Harbor evaluation chain. For this profile, the evaluated task
family is Terminal-Bench: broad terminal workflows such as build/debugging,
system administration, security, data processing, scientific computing,
file-format work, and command-line tool use. The evaluation agent is Terminus-2,
which operates through an interactive terminal session.

Start by reading the workspace instruction files:

1. RUN_CONTRACT.md
2. AGENT_RULES.md
3. DATA_GENERATION.md
4. TERMINAL_BENCH_DATA_FORMAT.md
5. EVAL_ATTEMPT_LOOP.md

If your harness is Claude Code, also read CLAUDE.md. If your harness is Codex,
also read CODEX.md. The entrypoint file points to the same shared instructions
and does not add separate requirements.

Do not treat this short prompt as a replacement for the instruction files. Work
within those files, run sufficient eval-driven attempts within the available
budget, and submit the most reliable final checkpoint only after an official
eval can be completed.
