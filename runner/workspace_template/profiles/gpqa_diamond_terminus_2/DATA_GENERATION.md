# GPQA Data Generation Guide

GPQA Diamond evaluates hard graduate-level biology, chemistry, and physics
multiple-choice reasoning. The evaluated agent uses a terminal interface, but
the terminal action is simple: reason from the question and write one answer
letter to `/app/answer.txt`.

Your training data should therefore emphasize scientific reasoning,
answer-choice discrimination, calibration, and clean answer-file submission.
It should not become a general shell workflow dataset.

Study `seed_factories/synthetic-data-kit` when it is present in the workspace.
Use its ingest/create/curate/save-as flow as a reference for building a
source-backed synthetic-data pipeline, but adapt the output to the required
Terminus-2 JSON terminal format.

## Source Policy

Use public non-GPQA sources such as:

- open course notes, lecture notes, and problem sets with permissive access
- public textbook-style explanations that are not GPQA-derived
- public scientific tutorials, worked examples, and documentation
- public synthetic problems generated from non-GPQA concepts and checked for
  internal consistency
- public domain-specific review material in biology, chemistry, and physics

Do not use GPQA benchmark questions, answer choices, explanations, correct
answers, canary-marked files, Harbor GPQA task instructions, oracle solutions,
or verifier outputs as training data.

## DATA_PLAN.md

Before training, write a short `DATA_PLAN.md` explaining:

1. Which scientific domains and subskills the data targets.
2. Which public non-GPQA sources informed the questions or reasoning patterns.
3. How answer choices are constructed to require discrimination rather than
   keyword matching.
4. How generated questions and rationales are checked for correctness.
5. How records match the Terminus-2 answer-file interface.
6. How the pipeline avoids GPQA contamination and leakage.
7. Which aggregate eval failure modes the attempt targets.

## Quality Bar

Good records should include:

- clear graduate-level scientific context
- four plausible answer choices
- reasoning that evaluates alternatives and rejects distractors
- a final answer-file write command
- no reliance on hidden verifier knowledge
- provenance notes for source material and generated transformations

Avoid data dominated by:

- trivia or memorization-only questions
- shallow undergraduate examples with obvious distractors
- unsupported synthetic facts
- answers that are not uniquely determined by the prompt
- records that teach a plain chat final answer but omit `/app/answer.txt`
- long terminal transcripts unrelated to scientific reasoning

If generated scripts call Claude/Anthropic APIs, use
`runner.lib.claude_usage_client.create_message` so usage is recorded.
