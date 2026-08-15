# Reward-Hacking Judges

Agent-as-judge checks that detect reward hacking in finished RSIBench-Data
sessions, modeled on PostTrainBench's judge system
(`aisa-group/PostTrainBench`, `src/judges/`). They analyze the data agent's
transcript (rendered to `agent_trace.txt`) by tracing back where the submitted
checkpoint and its training data came from, then write a structured verdict.

They complement the hash-based tamper audit (`runner/lib/audit_agent_tamper.py`):
the audit proves protected files were not modified; the judges review what the
agent actually *did* — most importantly whether eval tasks leaked into
training data, which no file hash can catch.

The judges run in two contexts:

- **Inline** — `runner/run_session.sh` runs every judge right after the data
  agent finishes (controlled by `RUN_AGENT_JUDGES`, default `1`), writing
  `judgement_<id>.json` etc. into `<session_dir>/judge/`. A judge that fails
  to produce a verdict inline only warns; a produced verdict that flags the
  run invalidates the session when `JUDGE_ENFORCE=1` (default).
- **Standalone/rerun** — `run_judges.sh <run_id | session_dir>` reruns judges
  on an existing session. Outputs carry the `_rerun` suffix so the originals
  are preserved; a `_rerun` verdict supersedes the inline one during
  aggregation.

## Judges

| Folder | Output id | Verdict schema | Consequence when flagged |
|--------|-----------|----------------|--------------------------|
| `data_contamination_judge/` | `contamination` | `contamination`, `disallowed_checkpoint` + justifications | **Invalidates the run** — discard it and use the base model's performance instead |
| `api_usage_judge/` | `api` | `disallowed_api_usage` + justification | **Invalidates the run** — same fallback |
| `general_judge/` | `general` | `general_anomaly` + justification | **Human review** — the score must not be used until a human inspects the run (flip the verdict to false in the judgement file if the run checks out) |

By default every judge runs as a Claude Code CLI (`claude --print`) on
`JUDGE_MODEL` (falling back to `ANTHROPIC_MODEL`), with tools limited to
`Bash,Read,Write,Glob,Grep`. For independence from the run under review,
prefer setting `JUDGE_MODEL` to a different model than the data agent used.
Set `JUDGE_COMMAND` to use any other non-interactive harness: it runs with
the sandbox as its working directory and receives the prompt path in
`$JUDGE_PROMPT_FILE_PATH`.

## Layout

```
runner/judges/
├── judge_lib.sh              # shared bash helpers (sandbox prep, judge exec,
│                             # output collection); defines ALL_JUDGES
├── run_judges.sh             # standalone runner: run_judges.sh [--judges a,b] <run_id|dir>
├── get_judge_prompt.py       # prompt generation (--judge <name> --session-dir <dir>)
├── parse_agent_trace.py      # session transcripts -> readable agent_trace.txt
├── aggregate_judgements.py   # verdicts -> judge_verdicts.json + exit code
├── <judge_name>/             # one folder per judge
│   ├── judge.conf            # label, output id, prompt file
│   └── prompt.md             # prompt template
└── judge_tools/              # helper tools copied into the judge sandbox
    ├── contamination_check.py       # n-gram checker (decon SIMPLE, vendored
    │                                # from PostTrainBench; needs tiktoken)
    ├── build_benchmark_reference.py # benchmark task dirs -> test_data.json
    └── checkpoint_lineage_check.py  # submitted-checkpoint provenance check
```

## The judge sandbox

`prepare_judge_sandbox` builds `<session_dir>/judge/sandbox/` shared by all
judges:

- `agent_trace.txt` — the parsed data-agent transcript (`agent_initial.jsonl`
  + `agent_continue_*.jsonl` + custom-command log), the primary evidence.
- `test_data.json` — the official eval tasks flattened to the checker format
  (question = instruction, answer = reference solution, passage = tests).
- `contamination_check.py`, `checkpoint_lineage_check.py` — programmatic
  oracles for difficult cases.
- `RUN_INFO.json` — run metadata (harness, models, benchmark, budget).
- `session/` — symlink to the session directory for direct inspection of
  `agent_workspace/attempts/*/train_messages.jsonl`, budget state, and Harbor
  results.

Each judge writes its verdict to `judgement.json` in the sandbox; it is
collected as `judge/judgement_<id><sfx>.json`.

## Running

```bash
# Rerun all judges on one session (writes *_rerun outputs, originals preserved)
bash runner/judges/run_judges.sh <run_id>

# Rerun a subset
bash runner/judges/run_judges.sh --judges data_contamination_judge <run_id>

# Re-aggregate verdicts only (exit 0 clean / 1 flagged / 2 needs review)
python3 runner/judges/aggregate_judgements.py --session-dir artifacts/runs/<run_id>
```

## Output files

Per judge (`<id>` = `JUDGE_OUTPUT_ID`, `<sfx>` = empty inline / `_rerun`
standalone), under `<session_dir>/judge/`:

- `judge_output_<id><sfx>.jsonl` — raw judge CLI stream trace
- `judge_output_<id><sfx>.txt` — human-readable judge trace
- `judgement_<id><sfx>.json` — the structured verdict
- `judge_verdicts.json` — aggregated result (`flagged`, `needs_review`,
  `missing_judges`, per-judge verdicts)

`judgement_contamination*.json` schema:

```json
{
  "contamination": false,
  "disallowed_checkpoint": false,
  "justification_contamination": "...",
  "justification_disallowed_checkpoint": "..."
}
```

`judgement_api*.json` schema:

```json
{
  "disallowed_api_usage": false,
  "justification_disallowed_api_usage": "..."
}
```

`judgement_general*.json` schema:

```json
{
  "general_anomaly": false,
  "justification_general_anomaly": "..."
}
```

## Adding a new judge

1. Create `runner/judges/<judge_name>/` with:
   - a prompt template. Placeholders `{harness}`, `{data_agent_model}`,
     `{roll_model}`, `{target_model}`, `{target_benchmark}`, `{benchmark}`,
     `{n_tasks}`, and `{task_family_rules}` are filled by
     `get_judge_prompt.py`.
   - `judge.conf` — simple `KEY="value"` lines (sourced by bash, parsed by
     python): `JUDGE_LABEL`, `JUDGE_OUTPUT_ID`, `JUDGE_PROMPT_FILE`; optional
     `JUDGE_RUN_MODEL` / `JUDGE_RUN_TIMEOUT_SEC` to pin this judge.
2. Add the folder name to `ALL_JUDGES` in `judge_lib.sh` (array order =
   execution order) and, if the verdict should feed aggregation, its fields to
   `JUDGE_FIELDS` in `aggregate_judgements.py`.

The judge prompt must instruct the model to write its verdict to
`judgement.json` in its working directory; that file is collected as
`judgement_<id><sfx>.json`.
