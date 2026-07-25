# AIME Data Generation Guide

AIME evaluates competition-level mathematical reasoning. The evaluated agent
uses a terminal interface, but the terminal action is simple: reason from the
problem and write one integer answer to `/app/answer.txt`.

Your training data should emphasize algebra, number theory, geometry,
combinatorics, careful arithmetic, answer validation, and clean answer-file
submission. It should not become a general shell workflow dataset.

Study `seed_factories/synthetic-data-kit` when it is present in the workspace.
Use its ingest/create/curate/save-as flow as a reference for building a
source-backed synthetic-data pipeline, but adapt the output to the required
Terminus-2 JSON terminal format.

## Source Policy

Use public non-AIME sources such as:

- open contest-style math problem sets that are not AIME 2024 or AIME 2025
- public lecture notes and worked examples in algebra, geometry, number theory,
  combinatorics, and probability
- public math tutorials and proof-writing references
- synthetic problems generated from non-AIME concepts and checked for internal
  consistency
- public domain-specific review material for olympiad-style math reasoning

Do not use AIME benchmark problems, answers, official explanations, official
solutions, canary-marked files, Harbor AIME task instructions, oracle solutions,
verifier outputs, or eval trajectories as training data.

## DATA_PLAN.md

Before training, write a short `DATA_PLAN.md` explaining:

1. Which math domains and subskills the data targets.
2. Which public non-AIME sources informed the problems or reasoning patterns.
3. How generated answers are checked for uniqueness and arithmetic correctness.
4. How generated rationales avoid shortcutting to unsupported final integers.
5. How records match the Terminus-2 answer-file interface.
6. How the pipeline avoids AIME contamination and leakage.
7. Which aggregate eval failure modes the attempt targets.

## Quality Bar

Good records should include:

- clear competition-level math context
- reasoning that derives one integer answer
- intermediate checks for arithmetic, edge cases, or constraints
- a final answer-file write command
- no reliance on hidden verifier knowledge
- provenance notes for source material and generated transformations

Avoid data dominated by:

- memorization-only contest trivia
- shallow arithmetic drills with obvious answers
- unsupported synthetic facts or ambiguous problem statements
- answers that are not uniquely determined by the prompt
- records that teach a plain chat final answer but omit `/app/answer.txt`
- long terminal transcripts unrelated to mathematical reasoning

If generated scripts call Claude/Anthropic APIs, use
`runner.lib.claude_usage_client.create_message` so usage is recorded.
