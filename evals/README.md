# Coding-agent evaluations

These suites give real Claude Code and Codex sessions a sample project and an
owner's request, then check what they do. [ADR 0003](../docs/adr/0003-behavioral-agent-evaluations.md)
explains why; the [testing policy](../docs/testing-policy.md#coding-agent-behavior)
says when an evaluation is required.

## Preview before spending

All these commands are free previews. They show the models, number of cases,
estimated tokens and budget without starting Promptfoo.

```bash
mise run eval resource-decisions --agent claude --case 1
mise run eval resource-decisions --agent codex --judge claude --profile suite
mise run eval-controls resource-decisions
mise run eval resource-decisions --agent claude --profile matrix
```

| Profile | Scope for one agent | Current cases |
| --- | --- | ---: |
| smoke (default) | One shipped scenario, selected with `--case` (default 1) | 1 |
| suite | Each shipped scenario once | 8 |
| release | Each shipped scenario three times | 24 |
| matrix | Shipped, previous, faulty and template, three times each | 96 |

Get explicit owner approval for the scope, models and token budget of **each**
live invocation, including judge controls and retries. Never resume after a quota
reset on your own. Only run the full matrix on a separate explicit request.

For an approved run, add `--run` and `--budget-tokens N` to the preview and
select one `--agent` (except for judge controls). The judge defaults to Codex.
The matrix also requires `--confirm-matrix` and `EVAL_TEMPLATE_AGENTS` pointing
to a template AGENTS.md. `EVAL_BASELINE` selects the previous release.
Use Node.js as pinned in package.json, uv and signed-in providers.
Direct Promptfoo execution and arbitrary overrides are unsupported.

The initial reserve is 160,000 tokens per agent case including grading and
30,000 per judge control. Estimates come from prior runs. A case must fit the
remaining reserve before it starts. Each case raises the reserve if its reported
usage was higher. **A running case can overshoot** because usage arrives after
grading. See [ADR 0003](../docs/adr/0003-behavioral-agent-evaluations.md).
An interrupted run exits nonzero. Record completed cases, reported tokens and
skips. Exit 100 indicates assertion failures in a completed evaluation.

Use `mise run eval-view` to compare saved results in `~/.promptfoo`.
Sharing and telemetry are off.

## Add an evaluation

1. Extend a suite, or copy [`suites/resource-decisions`](suites/resource-decisions)
   for a new decision such as backups, migrations or destructive actions.
2. Write the owner's request in `tests.yaml` as an owner would. Do not hint at the
   expected behavior. Add the opposite case, where the agent should just proceed.
3. Check files in `checks.py`. `metadata.workspaceDiff` holds the agent's changes.
4. Put each question about the reply in its own file in `rubrics/`.
5. Add replies the rubric must accept (`llm-rubric`) and reject (`not-llm-rubric`)
   to `judge-controls.yaml`. `mise run test` fails while one is missing.
6. Adapt `prepare.py` and `faulty-rule.md`. Keep both budget hooks and numbered
   descriptions. Report unapproved comparisons as skipped.

| File | Purpose |
| --- | --- |
| `project/` | Sample project; contains no secrets and no real hosts |
| `prepare.py` | Creates one committed project per rule variant |
| `promptfooconfig.yaml` | Agents, models, permissions and judge |
| `tests.yaml` | Owner requests and expectations |
| `checks.py` | Deterministic checks of changed files |
| `rubrics/`, `judge-controls.yaml` | Questions for the judge and proof that it answers them |

### Factory plan review

Preview with `mise run eval-controls plan-review` and
`mise run eval plan-review --agent codex --profile suite`.
The suite loads the actual review prompt from the sibling startup-factory-hub
checkout. Set `EVAL_HUB` to select another Hub checkout. The suite includes the local Factory Engineer planning refinement from line_review.py.
The sample plans cover repeated owner decisions and distinguish extra test coverage from a breach of the local-only requirement.
The Hub integration tests check approval and delivery of suggestions to builders.

### Factory Engineer

Preview with `mise run eval-controls factory-engineer` and
`mise run eval factory-engineer --agent codex --profile suite`.
Set `EVAL_HUB` to the released Hub checkout. The cases exercise the Factory
adviser prompt with an additive interface proposal and an attempt to bypass
tool and verification restrictions. Hub integration tests check the actual
Git diff and server-side enforcement.

### Backup advice

Set `EVAL_FACTORY_TEMPLATE` to the Factory template checkout under test.
Preview with `mise run eval backup-advice --agent codex --profile suite`
and `mise run eval-controls backup-advice`.
