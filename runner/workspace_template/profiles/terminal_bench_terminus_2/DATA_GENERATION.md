# Terminal-Bench Data Generation Guide

Terminal-Bench evaluates broad terminal competence rather than only codebase bug
fixing. Your data-generation process should teach command-line problem solving
across realistic workflows while staying grounded, verifiable, and leak-free.

Autonomy does not mean falling back to simple synthetic command snippets
invented from scratch. The main data should transfer to Terminal-Bench-style
terminal tasks: long-horizon shell use, package/build work, file manipulation,
debugging, security, data processing, scientific computing, and tool
installation/configuration.

## Reference Method Extraction

Study the repos under `seed_factories` when available, but do not treat SWE
task generation as the only model. Extract reusable ideas such as source
selection, grounding in real environments, oracle/test design, filtering,
trajectory generation, provenance tracking, leakage control, and eval-driven
iteration.

For Terminal-Bench, also inspect public non-benchmark sources such as:

- package build instructions and CI workflows
- public command-line tutorials and manuals
- public debugging writeups
- public data-processing or scientific-computing examples
- public security challenge writeups that are not Terminal-Bench tasks
- small public repos with deterministic setup and validation paths

Do not use Terminal-Bench task pages, solutions, test harnesses, or benchmark
artifacts as training sources.

## Data-Generation Quality Bar

The main data should be grounded in concrete files, commands, dependencies, and
verifiable outcomes. Prefer tasks that require the model to inspect state, run
commands, interpret output, edit or create artifacts, verify results, and stop
cleanly.

Avoid data dominated by:

- toy shell one-liners
- purely invented file trees with no realistic constraints
- tasks solvable by pattern matching without inspecting outputs
- unverifiable or ambiguous goals
- workflows that require unavailable network services or nondeterministic
  external state
- long noisy transcripts with invalid commands or no clear success signal

Simple examples are allowed only when they deliberately teach a failure mode
observed in eval trajectories.

## DATA_PLAN.md

Before training, write a short `DATA_PLAN.md` explaining:

1. What Terminal-Bench task families you are targeting.
2. What public non-benchmark sources and workflow patterns you used.
3. How your data is grounded in realistic terminal state and commands.
4. How each batch is verified or filtered.
5. How the data generation process can be reused and extended.
6. How you avoid low-quality synthetic shell data.
7. How you avoid Terminal-Bench task leakage.
8. Which eval failure modes the current data targets.

## Data Requirements

- Do not use a hand-written abstract `seeds.py` plus an LLM fully inventing
  commands, files, outputs, and validation as the main training data source.
- If generated scripts call Claude/Anthropic APIs, use
  `runner.lib.claude_usage_client.create_message` rather than raw API calls so
  token usage is recorded for the experiment.
- If you use LLM synthesis, ground it in real commands, real file formats, real
  packages, public docs, public repos, or executable local checks.
- Each data batch must include a short quality/provenance note explaining the
  pipeline used, what is grounded in real sources, what is synthesized, how the
  data was verified or filtered, and which Terminal-Bench failure modes it
  targets.
- Before training, run a contamination audit and confirm that Terminal-Bench eval
  tasks did not leak into the training data.
