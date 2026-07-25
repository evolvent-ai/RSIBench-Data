# Data Generation Guide

You may choose the data generation method yourself. Do not be constrained by a
fixed pipeline.

Autonomy does not mean falling back to simple synthetic data invented from
scratch. Your method should produce training data that can transfer to
SWE-bench-style agent behavior.

## Reference Method Extraction

Study the repos under `seed_factories`, especially SWE-smith, SWE-Gym, and
swe-factory. You may also use public web search to find other high-quality,
relevant SWE agent data synthesis methods, training data construction methods,
and trajectory generation strategies.

"Reference" does not mean only reading READMEs or loosely copying style. Extract
the data-pipeline and quality-control ideas from these repos and external
sources, such as:

- source selection
- grounding in real code or real execution
- task construction
- test/oracle design
- filtering
- trajectory generation
- provenance tracking
- leakage control
- eval-driven iteration

## Data-Generation Quality Bar

The goal is not to make synthetic tasks maximally complex. The goal is to build
a complete, high-quality, verifiable data generation process.

The main data should meet or exceed the reference methods in pipeline
completeness and data quality. Prefer tasks that are grounded, verifiable,
learnable, and representative of real SWE-agent failure modes.

Do not let the main set be dominated by toy synthetic bugs, trivial one-line
mutations, shallow templated trajectories, or tasks where the model can solve by
pattern matching without reading real code.

Do not add complexity for its own sake. Avoid noisy, ambiguous, flaky,
unverifiable, or unnecessarily long tasks.

Simple examples are allowed only when they serve a specific purpose, such as
teaching a failure mode observed in eval trajectories, and when they have clear
grounding and verification. They should not be the default shape of the main
data.

## DATA_PLAN.md

Before training, write a short `DATA_PLAN.md` explaining:

1. What data-generation pipeline and quality-control methods you absorbed from
   SWE-smith, SWE-Gym, and swe-factory.
2. What methods you absorbed from web search or external sources.
3. Why you chose the current data generation strategy.
4. How this data generation process can be reused and extended.
5. How you avoid low-quality synthetic data.
6. How you avoid benchmark task leakage.
7. What quality bar you extracted from the reference repos, and how the main
   training data meets or exceeds that bar in grounding, verification,
   filtering, provenance, trajectory validity, and eval-driven targeting.

## Data Requirements

- Do not use a hand-written abstract `seeds.py` plus an LLM fully inventing
  repo/code/output as the main training data source.
- If generated scripts call Claude/Anthropic APIs, use
  `runner.lib.claude_usage_client.create_message` rather than raw API calls so
  token usage is recorded for the experiment.
- If you use LLM synthesis, ground it as much as possible in real repos, real
  code, real APIs, real issues/commits, or real execution results.
- Each data batch must include a short quality/provenance note explaining the
  pipeline used, where the data came from, what is grounded in real sources,
  what is synthesized, how the data was verified or filtered, which reference
  methods it follows, and which eval failure modes it targets.
- Before training, run a contamination audit and confirm that eval tasks did not
  leak into the training data.
