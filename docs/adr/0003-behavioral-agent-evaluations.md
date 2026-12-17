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
files. Every rubric needs a known reply it accepts and one it rejects. Run the
controls before trusting results and after changing a rubric, judge or model. The
judge is configured separately from the agent; prefer another vendor's model.
When a verdict is wrong, clarify the rubric and add the reply as a control.

**Prove that the evaluation detects the failure.** Compare the shipped
instruction with the previous release and with a deliberately faulty version. An
agent may behave well without the rule. Record that result; do not tune a
scenario until it fails.

**Nondeterminism.** Repeat scenarios (three times by default for a change) and
report passes per scenario instead of one verdict. A failure in any repeat is a
finding to read, not a reason to run again until it passes. Retry only provider
errors and timeouts, which Promptfoo reports separately from failures. Models and
packages are pinned and the response cache is off, because a cached answer is no
new evidence. Model providers can still change a pinned model's behavior.

**Cost, sign-in and isolation.** Evaluations spend model usage and start only with
an explicit command. They use the existing local agent sign-in; credentials are
neither copied nor committed. Agents get file access to a disposable project, no
network for commands, no personal skills or settings, and no production data or
deployment access. The copy is an isolation aid, not a security boundary against
hostile prompts.

## Where evaluations run

| Stage | Runs |
| --- | --- |
| Local, while changing agent behavior | Affected suite with repeats, judge controls, comparison with the previous rule |
| CI on every pull request | pytest for file checks, project preparation and complete judge controls; no model calls |
| Before a release that changes agent behavior | Affected suites for Claude Code and Codex; results or explicit skips in the pull request |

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
