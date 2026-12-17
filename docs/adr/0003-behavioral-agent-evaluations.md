# ADR 0003 — Behavioral evaluations for coding-agent instructions

Accepted 2026-12-17

## Context

Skills, AGENTS.md files, prompts and templates change what a coding agent does.
Our tests check text, files and commands. They cannot show whether an agent
finds an instruction, understands it and acts on it: a rule can be present,
well linked and still ignored. Such failures reach owners as wrong decisions in
otherwise green projects. Agents also vary between runs, models and versions, so
trying a prompt once by hand is not evidence.

## Decision

Evaluate expected agent behavior with [Promptfoo](https://www.promptfoo.dev/) in
one shared suite, [`evals/`](../../evals/README.md) in this repository. It ships
the skill that most rules live in, and every Factory has a checkout of it.
Application templates evaluate their AGENTS.md with the same suite.

**Real agents, native integration.** Promptfoo's Claude Agent SDK and Codex SDK
providers start the real agent CLIs. They copy a committed sample project for
each test and return the agent's Git diff. Cases and providers are YAML. Python
only prepares projects and checks files. We add no runner or abstraction of our
own; pytest stays responsible for integration and Kubernetes tests.

**Deterministic checks first.** Anything observable in files, commands or
structured output gets a Python or built-in assertion: was a manifest written,
does it contain the owner's value? An LLM judge must never decide these.

**LLM judge for meaning.** Use `llm-rubric` only for what is expressed in free
text: did the agent ask, explain a risk, admit missing data? One rubric asks one
narrow question. A scenario normally combines both kinds: the rubric shows that
the agent asked, the file check that it waited.

**The judge is tested too.** Agent tests and judge controls share the same rubric
files. Every rubric needs a known reply it accepts and one it rejects. Treat
results as unverified until the controls pass for the current rubric and judge.
Prefer a different vendor for the judge when authorized.

**Consumption budget.** A single request for a regression check once expanded
to 96 agent sessions plus grading. Each invocation now previews one shipped
scenario by default. Judge controls preview separately. Every live run needs
explicit owner approval for its scope, models and token budget. A request to
implement, test or release a feature grants no such approval. Never run the
full matrix without a separate explicit request and `--confirm-matrix`.

The [runner](../../evals/run.py) requires `--run`, a positive token budget and
one agent for agent tests. It processes one case at a time. Promptfoo reports
usage only after the case, so the [hooks](../../evals/budget.py) reserve the
larger of the initial estimate and the most expensive observed case. Count
agent and assertion totals including reported cache tokens. Stop on missing
usage, provider errors or insufficient remaining budget. A running case can
exceed the budget. This is a stop between cases, not a provider billing cap.
Never retry or wait for quota resets without fresh authorization.

**Evidence.** Report passes per scenario for approved repeats. When authorized,
compare the previous and deliberately faulty instructions. Record cases that
already pass without the rule. Keep models and packages pinned and caching off.

**Isolation.** Use existing local sign-ins. Keep credentials out of the
disposable sample projects. Give agents no production data, deployment access,
personal skills or network for commands. Project copies cannot contain hostile
prompts securely.

## Where evaluations run

| Stage | Runs |
| --- | --- |
| Local, while changing agent behavior | Offline checks and preview only unless explicitly budgeted |
| CI on every pull request | Offline pytest checks, including controls coverage and budget enforcement |
| Before a release | Record authorized results, token usage and unverified skips in the pull request |

Scheduled or CI model runs need a dedicated account, a spending limit and a new
decision.

## Alternatives

- **Own pytest judge.** The first version worked, but needed its own process
  handling, retries, judge schema and reporting, and could not compare runs.
- **DeepEval.** Fits pytest and model grading well, but we would still have to
  build the isolated runs of both agent CLIs that Promptfoo includes.
- **Inspect AI.** Strong for sandboxed agent benchmarks. It is heavier than we need
  for local runs with an existing agent sign-in. We compared both tools on paper
  and built no trial with them.
- **Hosted evaluation platforms.** They add an account, cost and data transfer.
- **Text checks on instructions.** Cheap and kept for links and structure, but
  they say nothing about behavior.

## Consequences

Changes to skills, AGENTS.md, prompts, templates or agent workflows need an
evaluation with positive and negative scenarios. This covers questions before
migrations, backups, destructive actions, secret handling and spending as well as
avoiding needless questions. The [testing policy](../testing-policy.md#coding-agent-behavior)
defines the working rule. Node.js and a large development dependency are needed
to run evaluations; using the CLI is unaffected. Results are evidence for the
tested models and prompts, not a guarantee for every session.
