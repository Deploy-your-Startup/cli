# ADR 0002 — Factory CLI responsibilities

Accepted 2026-12-16

## Context

[ADR 0001](0001-single-cli.md) establishes `startup` as the public executable.
A developer can manage a portfolio, inspect one project's instructions or
review a Factory order. These tasks involve different repositories, permissions
and side effects. The command should make that scope clear before it runs.

## Decision

Use [`startup factory`](../../README.md#startup-factory-commands) for three kinds of work.

- **Workspace management.** `init` creates or resumes a Factory. `onboard` guides
  setup and opens the Hub when available. `status` inspects saved setup progress.
  `register` records a checkout under `projects/startups` in the portfolio's
  `projects.yaml`. Registration can commit and push registry changes and sync a
  connected Hub. The startup keeps its own Git history.
- **Local project work.** `skills` lists, activates and reads packages.
  `actions` lists and runs named commands. Both use the current startup Git root
  and a feature station, defaulting to `specify`. They can run independently
  of portfolio onboarding, model credentials and a running Windmill service.

- **Reading orders.** `runs list` and `runs show` read a local Hub's orders for
  terminals and other tools. They use the Hub's key on its own machine and
  never print it. They cannot start, approve, retry or publish an order.

The Hub owns the designer, orders and their recorded outcomes. Windmill
runs jobs on workers and handles suspension and resumption for approvals.
A successful local action cannot approve a plan, satisfy a mandatory Factory
check or authorize publication.

## How a station gets its tools

The startup commits two files alongside its code. `factory-interface.yaml`
(previously `startup-interface.yaml`)
maps resource IDs to paths and action IDs to fixed argument lists.
`factory.yaml` selects required packages in `skills`, optional packages in
`available_skills` and permitted actions in `tools` for each agent station.

For example, declaring `scripts.policy` makes it available for selection.
Only a station that selects it in `tools` can invoke it through
`startup factory actions run scripts.policy`. An explicit empty list allows
no project actions. Omitting `tools` preserves the worker's existing shell
policy. The local CLI provides no general shell command.

The shared engine resolves the committed files at local HEAD or at the
Factory run's pinned input commit. A worker activates required packages
before its first model request and can load optional packages on demand.
Each local call returns JSON independently. `read` loads its package for that
call. Actions run in the working tree and can observe local edits. Review
the code first because the action list does not sandbox it.

## Compatibility and future commands

The CLI pins the [local engine](../../src/cli/factory_harness.py) separately
from the [desktop Hub](../../src/cli/factory_app.py) and the
[workspace template](../../src/cli/factory_commands.py). Git and uv prepare
the engine and dependencies on first use. Inspecting a package must never
upgrade a workspace or restart the Hub. Compare engine revisions, station
and project commit when investigating differences between local and worker runs.

When the contract changes, check both engine versions against the same
project fixture, including denied actions. Update the relevant pins and
document any required upgrade before releasing.

Add a Factory subcommand when it manages the workspace or exposes a local
operation of the shared project engine. Keep orchestration and approval
state in the Hub. Keep general agent guidance under `startup skills` and
application creation under `startup bootstrap`. Update the README overview
and command help together when adding a command.
