# Testing policy and completion evidence

Integration tests are the default. Every behavior change needs a test of the
real application or tool; changed user flows also need E2E coverage. Use explicit
GIVEN / WHEN / THEN, independent fixtures and observable outcomes. Exercise real
persistence, scripts and public interfaces. Do not mock our own code; use local
stand-ins only for external boundaries that cannot run locally.
GIVEN / WHEN / THEN tests are the specification: do not write separate spec
documents. Specs that are not executed drift from the code; tests are checked
on every change. Record why a behaviour was chosen in an ADR or the change
description.

Unit tests are reserved for complex algorithms with meaningful edge cases or
invariants. Explain why isolated coverage is useful. They supplement integration
and E2E tests and never replace the required application scenarios. Routine
helpers, views, models and service workflows stay covered through integration
tests. Do not add unit tests merely to increase a coverage percentage.

## E2E coverage

Maintain a list of critical user flows and the integration/E2E scenarios that
cover them. For each affected flow cover success, invalid input and denied access
where applicable. A bug fix starts with a scenario reproducing the failure.
Browser checks should use the real running application and semantic locators;
tool E2E checks exercise the real command and its observable result.

A page-loading smoke test covers that specific scenario. It does not establish
that registration, writes, authorization, uploads or external integrations work.
Record uncovered flows in project documentation or issues and extend coverage as
those flows are changed. Keep optional provider checks explicit and record the
credentials or environment they require without storing secrets.

## Coding-agent behavior

Whenever a change introduces or modifies expected coding-agent behavior through
skills, AGENTS.md, prompts, templates or agent workflows, add or update a
behavioral evaluation in the [shared Promptfoo suite](../evals/README.md).
[ADR 0003](adr/0003-behavioral-agent-evaluations.md) explains the approach.

- Write realistic owner requests and test observable behavior, not wording. Cover
  when the agent should act differently and when it must not, such as a needless
  question.
- Use deterministic assertions for files and other verifiable outcomes, and
  `llm-rubric` only for meaning in free text.
- Give every rubric an accepted and a rejected reply in `judge-controls.yaml`.
- Preview first. Every live run, including controls and retries, requires
  explicit owner approval of scope, models and token budget. Use the budgeted
  runner. Never wait for quota resets or restart automatically.
- The full matrix needs a separate explicit request and `--confirm-matrix`.
  Record authorized comparisons, passes per scenario, models, consumption,
  stops and unverified skips in the pull request.

Changes that cannot affect agent behavior, such as fixing a typo, need none; say so.

## CI and release evidence

A green pipeline means the enabled checks passed. It does not prove complete
coverage of every feature. Report executed, failed and skipped checks separately;
a skipped provider scenario is unverified, not a pass. State remaining gaps when
reporting completion. Local checks alone do not prove a production deployment.

Preserve E2E as a deployment gate where the project deploys an application.
Every enabled shard must succeed before publishing or deployment. Use isolated
data for each shard, retain reports and failure logs, and clean up disposable
resources. Improve speed through caching and independent parallel checks rather
than removing required scenarios or hiding failures. Use the project's existing
make.sh and mise commands; shared workflows consume the same service contracts.

The portable documentation contract can be checked without application services:

```bash
python3 tests/test_agent_links_integration.py
```

Application integration and E2E checks remain the project's own commands.

## Development tunnel coverage

`tests/test_dev_tunnel_integration.py` exercises the public CLI with a real local
HTTP server and a cloudflared process stand-in. It covers endpoint output,
SIGINT/SIGTERM cleanup (including forced shutdown), isolated configuration,
missing dependencies, invalid/sensitive or nonlocal targets, unreachable origins,
startup stalls/partial logs and provider exits before/after connection. These
checks run in the regular test suite; they do not establish Cloudflare connectivity.

Live qualification requires an installed cloudflared and outbound Cloudflare
access: expose a local server containing only a harmless test response, run
`startup tunnel --url http://localhost:<port>`, request the printed HTTPS URL from
another client/device, then stop the command and check that its child exited.
For an iOS integration, also verify the app's actual API request from the device.
Record these checks as unverified when cloudflared, network access or a device is
unavailable. No credentials are needed for a Quick Tunnel.

For iOS, distinguish native `URLSession` API requests from navigation inside a
`WKWebView`. If the app uses `WKAppBoundDomains` together with
`limitsNavigationsToAppBoundDomains = true`, verify that an unlisted tunnel
hostname is rejected and that navigation succeeds after adding the appropriate
development domain and rebuilding. Start a new Quick Tunnel and confirm that its
changed hostname is covered by the development configuration before repeating
the request. Keep production domain restrictions unchanged. These domain checks
do not apply to `URLSession`; a successful native request does not establish
WKWebView compatibility. See
[WebKit's App-Bound Domains documentation](https://webkit.org/blog/10882/app-bound-domains/).

## Private Factory installation

Run `mise run test tests/test_factory_remote_integration.py` for target validation,
host key rejection, dry run, cancellation, namespace conflicts and repeat
installation over real SSH. On a dedicated, authorized private VM verify an
empty install, authenticated state, repeated install, status and browser access
using [the pilot instructions](remote-factory.md). Use synthetic data only.

## Local Factory skills and actions

Run `STARTUP_TEST_FACTORY_ENGINE=1 mise run test tests/test_factory_harness_integration.py`
to include the real pinned engine on a fresh machine. Git and uv need network
access on the first run. The suite checks the single executable, station access,
committed reads, denied paths, modified packages and process exit status.

### SSH access coverage

`test_kube_tunnel_e2e.py` exercises a fresh diagnostic and a rejected policy
alongside real SSH and native Kubernetes reconnects. BYOS enrollment and denied
access run in `test_byos_finalize_integration.py`. The real bootstrap fixture
in `test_kpis_bootstrap_integration.py` checks the generated CI key. Provider
acceptance of hybrid signatures requires separate verification.
