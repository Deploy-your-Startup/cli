# Startup CLI contributor instructions

Use `startup` as the only public CLI. Add Factory commands under `startup factory`.
Keep helpers internal. Do not install or document separate executables for users.
See [the single CLI decision](docs/adr/0001-single-cli.md).

The `startup` CLI lets developers and coding agents ship a startup in their own
accounts. Product reference: [Deploy Your Startup](https://deploy-your-startup.com)
and its [quickstart](https://deploy-your-startup.com/get-started). The public
first-deploy path targets macOS, Hetzner, Django/FastAPI, Postgres and HTTPS;
verify support before claiming another stack or provider. Preserve user
ownership of code, infrastructure and deployment configuration, and keep the
shared workflow reusable across application stacks.

```bash
mise run format   # applies formatting and fixes
mise run lint     # only checks formatting, lint and types
mise run test     # pytest
mise run test-vault
```

## Where the rules live

| Topic | Source |
|---|---|
| Tests and completion claims | [Testing policy](docs/testing-policy.md) |
| Skills, AGENTS.md, prompts and agent workflows | [Behavioral evaluation rule](docs/testing-policy.md#coding-agent-behavior), [ADR 0003](docs/adr/0003-behavioral-agent-evaluations.md), [runnable suites](evals/README.md) |
| Vault handling changes | [Ansible Vault compatibility](docs/vault-compatibility.md) |
| Shared clusters | [Shared startup clusters](docs/shared-clusters.md) |
| README, quickstarts, examples | [Writing public documentation](docs/public-documentation.md) |
| Terminal output | [Terminal design](docs/terminal-design.md) |
| Releases | [Releases](docs/releases.md) |

## Tests

- Run the real CLI as a subprocess (`python -m cli.startup ...`) or call a
  public entrypoint. For GitHub, put a fake `gh` on PATH backed by bare git
  repositories (`tests/test_sync_versioning_integration.py`).
- SSH commands run against a real SSH server in a local Docker container; only
  Kubernetes gets a stand-in (`tests/test_shared_cluster_data_integration.py`).
- Cover agent behavior changes with evaluations. Preview only by default.
  Each live run (including controls and retries) requires explicit owner approval
  of scope, models and token budget. Use the budgeted runner. Never auto-resume.
  The full matrix requires a separate explicit request and `--confirm-matrix`.
- Replace a nearby unit test of a routine helper with an integration scenario.

## Repository workflow

- `src/cli/startup.py` registers the command groups; each group's Click
  definitions live in `src/cli/commands/` or its `*_commands.py` module, and
  implementations in the modules they call. Read the command and its tests
  before changing it.
- Keep files and functions small: one topic per module, Click callbacks only
  parse options and delegate, and a function does one step. Ruff enforces
  complexity, branch and statement limits; the per-file ignores in
  `pyproject.toml` only list older code. Split such a function when you change
  it and remove its entry; never add one. Prefer a new module over growing a
  file past a few hundred lines.
- Use global uv, the committed `.python-version` and `mise -C <checkout> run
  <task>`. Pinned tools run through uv. Do not add git hooks.
- User commands stay independent of this checkout; installation provides its
  runtime dependencies.
- Bootstrap is resumable: preserve existing repositories, customizations and
  encrypted configuration.
- Projects pin releases of `Deploy-your-Startup/deploy`, or of the fork in
  `deployment/shared-roles.source`; `shared_source.py` resolves which one, and
  workflows that still call `<owner>/deploy-your-startup` keep their owner copy.
  `startup update` moves the sole deployment reference in
  `.github/workflows/startup.yml` to a published release and migrates supported
  older callers (`project_version_update.py`, on top of
  `ansible pin`); it never publishes a release. `--version latest` unpins
  instead (`project_follow.py`); the single reference records `main`. Older releases retain their legacy
  pin/checksum and follow-marker contract for rollback. `project_runtime.py`
  probes the separately locked CLI before deleting legacy pins;
  `template_deployment_contract.py` enforces application-template prerequisites. `startup migrate deploy`
  (`project_migrate.py`) moves an owner-copy project once to the current
  release and grants the shared build its nested permissions
  (`workflow_pins.grant_build_permissions`), which GitHub does not extend
  across owners. Bootstrap pins templates that ask for `deploy_repository` to the
  latest release (`wizard/steps/shared_deployment.py`); only older templates
  get an owner copy. `startup sync` (`sync_release.py`) only maintains those
  legacy owner copies; never move a published tag. Keep all of this distinct from
  `startup template update`, which renders the project's current shared
  repository and pin instead of its original answers (`template_deploy_pin.py`).
- The `deploy-your-startup` skill ships twice with identical content:
  `skills/deploy-your-startup/SKILL.md` and `src/cli/agent_skills/`. Update
  both; `tests/test_agent_skill_integration.py` fails on drift.
- When commands or release behavior change, check README, CLI help, test docs
  and packaging comments together. Git tags are the public installation path.

## Guardrails

- Never put credentials in command arguments, logs or committed files; secret
  examples use Keychain and stdin with an initial `--dry-run`.
- Require authorization for destructive operations.
- Browser setup and account-dependent operations need live verification; local
  tests do not establish a successful first deployment. Verify Actions and
  HTTPS before reporting a deployment as successful.
