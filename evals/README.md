# Coding-agent evaluations

These suites give real Claude Code and Codex sessions a sample project and an
owner's request, then check what they do. [ADR 0003](../docs/adr/0003-behavioral-agent-evaluations.md)
explains why; the [testing policy](../docs/testing-policy.md#coding-agent-behavior)
says when an evaluation is required.

## Run

You need Node.js (see `package.json`), uv and a signed-in agent: `codex login` or
`claude auth login`. **Runs spend model usage** and never start on their own.

```bash
# Is the judge reliable? Known good and bad replies, no agent.
mise run eval-controls resource-decisions

# The shipped instructions with both agents. Exit code 100 means a failed case.
mise run eval resource-decisions --repeat 3

# One agent, or one scenario.
mise run eval resource-decisions --filter-providers codex-shipped --filter-pattern '^8 '

# What does the rule change? Shipped, previous release and faulty rule side by side.
mise run eval resource-decisions --filter-providers '^codex-(shipped|without|faulty)$' --repeat 3

# An application template's AGENTS.md alone, without the skill.
EVAL_TEMPLATE_AGENTS=/path/to/template/AGENTS.md \
  mise run eval resource-decisions --filter-providers codex-template

# Compare saved runs: open an evaluation, then choose Compare.
mise run eval-view
```

Other Promptfoo options work unchanged, for example `-o results.json`,
`--tag model=x` or `--filter-errors-only`. `EVAL_JUDGE=codex|claude` selects the
judge from [`judges/`](judges); use the vendor you are not testing when both are
signed in. `EVAL_BASELINE=<tag>` selects the release for `*-without`. Change the
pinned models in `promptfooconfig.yaml` and `judges/` deliberately and rerun the
controls.

Promptfoo stores results in `~/.promptfoo`. Replies and diffs of the sample
projects stay on your machine; sharing and telemetry are off.

## Add an evaluation

1. Extend a suite, or copy [`suites/resource-decisions`](suites/resource-decisions)
   for a new decision such as backups, migrations or destructive actions.
2. Write the owner's request in `tests.yaml` as an owner would. Do not hint at the
   expected behavior. Add the opposite case, where the agent should just proceed.
3. Check files in `checks.py`. `metadata.workspaceDiff` holds the agent's changes.
4. Put each question about the reply in its own file in `rubrics/`.
5. Add replies the rubric must accept (`llm-rubric`) and reject (`not-llm-rubric`)
   to `judge-controls.yaml`. `mise run test` fails while one is missing.
6. Adapt `prepare.py` and `faulty-rule.md`, compare the variants and report the
   result, including scenarios that also pass without the rule.

| File | Purpose |
| --- | --- |
| `project/` | Sample project; contains no secrets and no real hosts |
| `prepare.py` | Creates one committed project per rule variant |
| `promptfooconfig.yaml` | Agents, models, permissions and judge |
| `tests.yaml` | Owner requests and expectations |
| `checks.py` | Deterministic checks of changed files |
| `rubrics/`, `judge-controls.yaml` | Questions for the judge and proof that it answers them |

### Factory plan review

Run `mise run eval-controls plan-review` and `mise run eval plan-review`.
The suite loads the actual review prompt from the sibling startup-factory-hub
checkout. Set `EVAL_HUB` to select another Hub checkout. The sample plans
distinguish extra test coverage from a breach of the local-only requirement.
The Hub integration tests check approval and delivery of suggestions to builders.
