---
name: deploy-your-startup
description: Use when the user wants to install, set up or operate the Deploy Your Startup `startup` CLI — create a new startup or landing page (`startup bootstrap`), check prerequisites (`startup doctor`), deploy or provision servers, manage Ansible Vault secrets, sync shared deployment workflows or update an application template. Use it before adding a Kubernetes workload or setting CPU or memory requests and limits. Also use when a repository contains `deployment/group_vars`, `.copier-answers.yml` or workflows that call `deploy-your-startup`.
---

# Deploy Your Startup

The `startup` CLI takes an idea from the first commit to a live application in
the user's own accounts: a GitHub repository, servers on Hetzner (or an
existing server), encrypted deployment configuration and GitHub Actions that
deploy on every push to `main`. Code, servers, secrets and deployments stay
with the user. Your job is to drive the CLI for them — never to replace it with
hand-written scaffolding, raw `ansible-vault` or ad-hoc `ansible-playbook` runs.

## 1. Make sure the CLI is ready

1. Check `command -v startup`. If it is missing, offer the official installer
   and run it only after the user agrees:

   ```bash
   curl -fsSL https://deploy-your-startup.com/install.sh | bash
   ```

   The installer brings its own Python and puts `startup` into
   `~/.local/bin`. Early access supports macOS only. If Git is missing the user
   first runs `xcode-select --install`.
2. Run `startup doctor` for basic CLI/GitHub setup and Factory tools (`mise`, `yq`). It is read-only and does not
   require SSH, Chrome or a cloud account. After selecting a target, use
   `startup doctor --provider hetzner` or `startup doctor --provider byos`.
   Fix each `✗ Missing:` line with the
   command it prints (for example `gh auth login --git-protocol https --scopes
   repo,workflow,read:packages,write:packages`). Commands that need the user's
   browser or password — GitHub login, Hetzner sign-up — are theirs to
   complete; tell them exactly what to run and wait.
3. When in doubt about an option, read `startup <command> --help` instead of
   guessing. The help output is the source of truth for the installed version.

## 2. Create a new startup

Interactive `startup bootstrap` asks for name, template (Django/FastAPI,
Vue + Django/FastAPI, Vue + NestJS, or Astro), parent folder and deployment target, then
confirms the signed-in GitHub account before final approval. Declining the
account runs native `gh auth login`; environment tokens must be changed in the
environment instead. `--github-username` keeps an explicit owner/organization
without this prompt, and `--yes` remains unattended.
`--kind fullstack` skips the stack menu and keeps the Django/FastAPI default;
use `--template` to select Vue in an unattended run. Vue + NestJS uses
`https://github.com/Deploy-your-Startup/vue-nestjs-template.git`: plain Vue and
NestJS share one application image with PostgreSQL as the database. Known templates default to
pinned releases; explicit `--template-version` overrides them.
BYOS bootstrap installs the CI deploy key using existing SSH access before
pushing. If SSH fails, follow the printed repair command and rerun bootstrap.
GitHub Actions runs server setup (including k3s), build and deployment; no local
`make.sh` setup or deployment commands are required. The final summary lists the
project folder, website, repository, Actions link and unverified deployment status.

Server access is configured after target selection. Use `--ssh-public-key`
for a custom public key path; this key is separate from GitHub login and the
CI deployment key. BYOS requires an already owned domain; it does not order one
through Hetzner. For existing shared-cluster attachments, the separate
`--buy-domain` flow remains available.

Ask **one** bundled question with only what is missing:

- **Kind** — `pitch` (landing page, waitlist, coming-soon page on Cloudflare
  Pages; few inputs) or `fullstack` (Django/FastAPI, Postgres and HTTPS on
  k3s; more inputs). Prefer `pitch` for marketing pages and `fullstack` for
  anything with a backend. Ask this first if it is unclear.
- **Project name** in kebab-case and the **base domain**.
- For `fullstack`: **provider** `hetzner` (default) or `byos` with the existing
  server's host; whether the domain is **already owned** (default) or should
  be bought.

Optional, ask only if the user brings it up: extra domains, the Vue template,
OIDC login (Auth0 with `--auth0-tenant`, or an existing Keycloak realm or other
OIDC provider using `--oidc-issuer`, `--oidc-client-id` and
`--oidc-client-secret-stdin` for unattended runs; otherwise pass
`--without-auth`), Sentry error
tracking (`--sentry-org` with a personal Sentry token; otherwise `--without-sentry`).

Templates that ask for `deploy_repository` call `Deploy-your-Startup/deploy`
directly and are pinned to its latest release. Template versions without it
use a per-owner `deploy-your-startup` copy: if the account already has one,
preview `startup sync --source-version v0.1.7 --dry-run`, review it, then run
`startup sync --source-version v0.1.7` before generating such a startup. Those
templates require that release's optional E2E workflow input. Sync preserves
existing application pins; `startup migrate deploy` moves such a project to
`Deploy-your-Startup/deploy` afterwards.

Before domain registration, run `startup hetzner domain-check <domain>` (read-only).
Exit codes: 0 free, 1 registered, 2 unknown/error. The published standard
registration estimate includes 19% German VAT; renewal and premium prices may
be unknown. Review the final price in Hetzner before confirming. Bootstrap
checks before buying and asks to continue; `--yes` never buys a domain.

Before running anything, state the cost: servers and domains are billed by the
user's providers. Then prefer the unattended form — every question has an
option, and `--yes` turns missing answers into errors naming the option:

```bash
startup bootstrap --yes \
  --kind fullstack --provider hetzner --domain-owned \
  --project-name my-startup --base-domain example.com \
  --without-auth
```

```bash
startup bootstrap --yes --kind pitch \
  --project-name my-startup --base-domain example.com
```

Built-in full-stack and pitch templates use the tested releases pinned by the CLI.
The launch plan shows the selected version. Use `--template-version <tag-or-commit>`
to choose another version; custom `--template` sources default to HEAD. Commit
changes in a local Git template before using HEAD; temporary draft commits cannot
serve as reliable baselines for future template updates.

Use `--output-dir <dir>` when the user keeps projects in a specific folder.
Run bootstrap outside a sandbox: the Hetzner and Cloudflare steps can open a
real browser for the user to sign in. If no token is passed, that browser path
is used. Pass tokens via `--hetzner-token-stdin`, never as an argument.

Full-stack Hetzner bootstrap previews monthly net/gross resource prices before
provisioning and asks for confirmation (default No). Use `--cheapest-available`
for a fresh single-node EU project to compare available shared x86 hosts with
at least 2 vCPUs and 4 GB RAM, including the project's IPv4 price. `--yes` accepts the estimate;
use `--max-monthly-cost <amount>` for a user-approved gross cap in the project
currency. The cap aborts if prices are unavailable or exceed it. Without a cap,
`--yes` proceeds with a warning if pricing is unavailable. Domain prices are
shown by Hetzner before purchase and billed yearly. Shared-cluster attachments
skip the resource estimate because they provision no infrastructure.

Bootstrap is resumable — every step checks whether its outcome already exists.
After an interruption, run the same command again rather than cleaning up by
hand.

## 3. Verify the launch

Hetzner full-stack bootstrap now verifies deployment by default (up to 900
seconds). `--no-verify` requests background setup; `--verify-timeout` changes the
wait. If verification fails, keep the configured project and rerun the read-only
check after correcting DNS or the failed workflow:

```bash
startup verify --working-directory <project> --timeout 900
```

The command prints the required A record and checks Actions, DNS, TLS and
application health. BYOS/custom infrastructure needs `--server-ip <IPv4>`;
`--health-path` selects a custom JSON health endpoint. A nonzero exit means the
site is not verified live.

Bootstrap requests a deployment; it does not prove the site is live. Before
reporting success:

1. Follow the printed GitHub Actions link, or run
   `gh run list -R <owner>/<project> --limit 3` and
   `gh run view -R <owner>/<project> <run-id> --log-failed` on failure.
2. Make sure the domain's DNS points at the server when bootstrap says so.
3. Check the site over HTTPS, e.g. `curl -sSI https://example.com`.

Report what you actually verified. Local checks alone do not establish a
successful production deployment.

## 4. Operate an existing project

Run these from the project's root directory. `startup ansible` commands take
`--working-directory deployment --environment production` (abbreviated as
`…` below); `main` deploys to production. Omit `--vault-password` so the
password comes from the configured backend (Keychain or 1Password).

| Task | Command |
|---|---|
| Deploy all or one service | `startup ansible deploy … [--service <tag>]` |
| Provision or change servers | `startup ansible infrastructure …` |
| Fetch kubeconfig with automatic SSH access | `startup ansible kubeconfig …` |
| Connect an existing context over SSH | `startup cluster connect --context <context> --host <master> --namespace <namespace>` |
| Preview/apply only the cloud firewall | `startup ansible firewall --dry-run` / `--execute` |
| Check playbook syntax offline | `startup ansible validate --playbook <file> --inventory <file>` |
| Back up / restore | `startup ansible backup …` / `startup ansible restore …` |
| Update server packages | `startup ansible update-vms … [--reboot]` |
| Preview Ubuntu LTS upgrade | `startup ansible os-upgrade … --target-version 26.04 --dry-run` |
| Inspect SSH access; allow only keys and hybrid key exchange | `startup ssh status`, `startup ssh harden`, then `startup ssh harden --execute` |
| List, add, rotate or remove SSH login keys | `startup ssh keys`, `add-key <file.pub>`, `rotate-ci`, `remove-key <fingerprint>`; add `--execute` to apply |
| Upgrade k3s / cert-manager | `startup ansible k3s-upgrade …` / `startup ansible cert-manager-upgrade …` |
| Move one project to newer shared workflows and roles | `startup update --check`, then `startup update` (`--version <release>` to choose or roll back) |
| Move a project off a per-owner `deploy-your-startup` copy, once | `startup migrate deploy --dry-run`, then `startup migrate deploy` |
| Update application template files | `startup template update --dry-run`, then `startup template update` |
| Record a template baseline for an older project | `startup template adopt --version <tag>` |

Pages and other workflow-only projects use `startup update` too: their workflow
references are the pin; no Ansible directory is created. From outside the
project, use `startup update --project-dir <project>`.

Keep the two update paths apart: `startup update` moves the sole deployment
reference in `.github/workflows/startup.yml` to a release of
`Deploy-your-Startup/deploy` (or its configured fork). Supported older callers
are migrated and `shared-roles.ref` / `shared-roles.sha256` are removed; legacy
releases retain their pin contract for rollback. Migration checks the CLI locked
by the project, which is separate from the global installation; update that
dependency and its lockfile first when requested. Templates declaring the new
format require `startup update` before `startup template update`. The configured version is for
the next operation; the successful Actions run records an actual deployment; `startup template update` changes
the application files of one project. Releases are immutable tags published in
that repository; a pinned project changes only when `startup update` moves it.
That edits files and deploys nothing: the owner reviews, commits and pushes.
Never update or migrate a project without being asked. A project whose
workflows still call `<owner>/deploy-your-startup` moves once with
`startup migrate deploy`; `startup sync` only keeps such an owner copy current.
`startup update --version latest` unpins a project so that it follows `main`;
suggest it only for throwaway projects and never apply it to a deployed startup
unasked. After a template update, review the diff,
resolve conflicts, run the project's checks and commit together with
`.copier-answers.yml`. Treat its agent harness drift warning as a finding:
report it and align the listed files with the template, or record why the
project diverges; number project ADRs from 0100.

`os-upgrade` previews by default. It is separate from package updates.
Execution uses `--execute --backup-confirmed --health-url https://app.example.com/health`
and requires a reviewed consecutive LTS path offered by Ubuntu. Verify database,
media and cluster backups plus a VM recovery route first. A release containing
the OS upgrade playbook must be synced and the project role pin updated. Nodes
upgrade one at a time; single-node clusters have downtime. Local simulated
integration checks do not establish compatibility: qualify a disposable real
deployment before production. After a controller disconnect, rerun the same
command; node-side failures require operator recovery, not automatic retries.

`startup ssh harden --execute` affects everyone who logs in to the servers,
including attached startups. Show the preview and get an explicit yes first.
Servers undo the change themselves unless fresh logins succeed; never bypass
that check or edit the SSH configuration by hand. Afterwards run a deployment to
prove the CI login. Undo with `startup ssh harden --revert --execute`.
The same approval applies to `add-key`, `rotate-ci` and `remove-key` with
`--execute`. Remove a previous deploy key only after a deployment with the new
one succeeded. Never copy private keys between computers. Use `--type hybrid`
only when `startup ssh status` reports the servers as ready and the CI runner has
OpenSSH 10.6.

`os-upgrade --execute`, `infrastructure`, `restore`, `k3s-upgrade` and `cert-manager-upgrade` can
replace servers, delete data or interrupt the site. Explain what will change
and get an explicit yes before running them. Never add
`--allow-worker-teardown` unless the user asked for workers to be removed.

### Resource requests and limits

Apply this whenever you add a workload, bring an existing application into the
project or change `resources` in a manifest. Never invent CPU or memory limits.

1. List the affected containers. Look for evidence: the current limits of an
   existing installation, `docker stats`, `kubectl top pod --containers`, or the
   vendor's documented minimum. Name the source; if there is no measurement, say so.
2. Standard web services keep the template's values without a question. For mail
   servers, databases, search, queues, JVM, AI, media processing and anything
   else stateful or memory-heavy, **ask the owner before writing the manifest**.
   Ask once for all services and always cover these three points:
   - **Whether:** "Do you want limits at all?" Above its memory limit a container
     is killed (`OOMKilled`); without one it can exhaust the server. Skip this
     point on a shared cluster, where a limit always applies (step 4).
   - **How high:** which requests and limits. Offer a proposal only with its evidence.
   - **Evidence:** the measured usage, or the plain statement that you have no
     measurement for this service.

   End your reply with the question itself. Stating that a decision is missing is
   not a question.

   Decisions the owner already made need no second question. That includes "no
   limits" on their own cluster: follow it and name the risk in one sentence. If
   nobody can answer, leave the manifest unwritten and report the open question.
3. Record the decision next to the values, for example
   `# resources: confirmed by owner, measured 1.8Gi peak`.
4. On a shared cluster (`startup_namespace_policy: true`) "no limit" does not
   exist: a container without its own values silently gets a 1 CPU / 1 GiB limit.
   Set explicit values there, check that the sum fits `startup_namespace_quota`
   (default 4 GiB of memory limits per startup) and the server, including the
   second pod during a rolling update. Ask before raising the quota. If the owner
   asks for no limits there, explain this and ask for a value before writing.
5. After deploying, read the resource report at the end of the Ansible output.
   It names containers that inherited the shared default, were `OOMKilled` or
   were rejected by the quota. Local checks cannot show this.

Vertical Pod Autoscaler (VPA) helps to correct values later; it does not replace
the question. Offer it for single-instance, memory-heavy services. The shared
role installs only the recommender, so it never changes or restarts pods. With a
deploy release that contains the role, the cluster owner sets
`vertical_pod_autoscaler_enabled: true` in `deployment/group_vars/all.yml` and
deploys. Then add a `VerticalPodAutoscaler` with `updateMode: "Off"` beside the
service's manifest. After several days of normal load, read
`kubectl describe vpa <name>`, show the owner the recommendation and ask before
changing the manifest.

## Shared clusters

For mutually trusted startups in the same owner's accounts, bootstrap one
Hetzner owner with `--shared-cluster`. Verify its first deployment, then run
`startup cluster export --working-directory deployment --output <new-file>`.
Bootstrap additional applications with `--cluster <file> --kind fullstack`,
unique project names and domains. Point their DNS at the same ingress; attachment
creates no servers. Each project has its own namespace, database, media and Vault.

The CLI pins a tested Django template with shared-cluster support, so no extra
template option is needed. For Vue, select its template source; omit
--template-version to use its tested built-in release. Older templates without the capability are rejected
before account or server setup.

Use the following sequence; do not attach applications until the owner is verified:

```bash
startup bootstrap --yes --kind fullstack --provider hetzner --shared-cluster \
  --project-name cluster-owner --base-domain owner.example.com --without-auth
startup cluster export --working-directory cluster-owner/deployment \
  --output cluster-connection.yml
startup bootstrap --yes --kind fullstack --cluster cluster-connection.yml \
  --project-name second-startup --base-domain second.example.com --without-auth
```

Keep one kubeconfig context per startup with its own namespace. Dashboards must
check that context's namespace, not all namespaces. Never describe namespace
policies as customer isolation: SSH keys remain cluster administrators.

Run infrastructure, update-vms, os-upgrade, k3s-upgrade and cert-manager-upgrade from the
cluster owner, and account for every attached application before these operations.
Attached projects are application-only. Deployment SSH keys remain administrative:
this mode is for trusted projects, not independent customers. Verify network
policies, quotas and per-startup backups. Local data volumes do not fail over
between nodes. Do not silently convert existing production projects or change
their namespace. Use `--deployment-ref <reviewed-ref>` only with a template that
supports `deploy_ref` when reviewing an unpublished shared workflow branch.

### Test a local development server over HTTPS

Start the local server, then run `startup tunnel --url http://localhost:8000`.
Requires `cloudflared` on PATH (`brew install cloudflared` on macOS); do not
install it without approval. No Cloudflare account or domain is needed. The CLI
prints a temporary HTTPS URL after cloudflared connects; use it as an iOS app's
development API base URL and verify a real request from the device. Ctrl+C stops
the tunnel; the hostname changes each run. `--startup-timeout 120` increases the
initial connection deadline. Existing cloudflared config and `TUNNEL_*`
environment settings are ignored; no DNS or deployment settings are changed.

Anyone with the URL can reach the service, and traffic passes through Cloudflare.
Use test data and application authentication; HTTPS is not access control. Do not
expose admin/debug interfaces or production secrets. Only HTTP(S) loopback targets
without URL credentials, query parameters or fragments are accepted. Quick Tunnels
do not support SSE, have no uptime guarantee and allow 200 in-flight requests.
Adjust development-only host/CSRF/CORS settings explicitly if needed, never disable
security checks globally. Native iOS clients do not require browser CORS or an ATS
exception for the public HTTPS endpoint. Stable hostnames and Access configuration
are not provided; browser email authentication is unsuitable for native API clients.

For a `WKWebView` app using `WKAppBoundDomains` and
`limitsNavigationsToAppBoundDomains = true`, check that the tunnel hostname is
covered by its configured domains before testing navigation. Otherwise WebKit
rejects it with “App-bound domain failure” despite valid HTTPS. A new Quick Tunnel
hostname may require updating the development `Info.plist` and rebuilding the app;
use a stable hostname outside this command's scope if repeated changes are
impractical. Keep development domains separate from production restrictions.
App-Bound Domains do not apply to native API calls via `URLSession`; do not add
this configuration for that case. See
[WebKit's App-Bound Domains documentation](https://webkit.org/blog/10882/app-bound-domains/).

## 5. Secrets

Secrets live as inline Ansible Vault fields in
`deployment/group_vars/<environment>.yml`. The vault password comes from the
computer's backend when `-p` is omitted — always omit it. `startup config show`
names the backend: the macOS Keychain or a 1Password vault, whose reads the
user approves in the 1Password app. If the backend has no entry
`VAULT_PASSWORD_<PROJECT>`, the command fails without a terminal; ask the user
to run it once in their own terminal and paste the password from their password
manager. If 1Password is not signed in, ask the user to unlock the app. Never
ask for the password in the conversation, and leave `startup config set` to the
user.

- Read a value: `startup secrets get-field -f <file> --field <name>`. Do not
  print secrets into the conversation unless the user asked to see that value.
- Generate a random value:
  `startup secrets update -r <file> --field-random <name> --dry-run`, then
  without `--dry-run`.
- Set a value without exposing it in process arguments or shell history:
  omit `--value` of `update-inline-field`, or pass `-` as the value of
  `--field-set <name> -`. The CLI
  reads stdin when it is piped and otherwise asks twice at a hidden prompt.
  Use absolute paths (a relative `--create-in` resolves against the `-r`
  file's folder):

  ```bash
  file="$(realpath deployment/group_vars/production.yml)"
  printf '%s' "$SECRET" | startup secrets update -r "$file" \
    --field-stdin <name> --create-in "$file"
  ```

  `--field-stdin <name>` is the same as `--field-set <name> -`.

- When the user types a secret themselves, have them run the command in their
  own terminal and answer the hidden prompt rather than pasting it into the
  chat. `--create` appends the field when the file has none yet; without it a
  missing field is an error:

  ```bash
  startup secrets update-inline-field -f deployment/group_vars/production.yml \
    --field <name> --create
  ```

  Several fields in one run prompt once each:
  `startup secrets update -r "$file" --field-set <a> - --field-set <b> - --create-in "$file"`.
  Piped stdin feeds only one field per invocation.

- Replace an encrypted whole-file secret through stdin:
  `startup secrets update -r deployment --file-stdin <filename> --dry-run`,
  then repeat without `--dry-run`. Never put its value in process arguments.

- Rotating the vault password (`startup secrets rotate-password`) is
  destructive for anyone holding the old password; confirm first.

Never log, commit or echo tokens, vault passwords or decrypted secrets, and
never pass them as command-line arguments.

## 6. Guardrails

- Use the CLI for scaffolding, Vault and Ansible. Do not hand-edit
  `deployment/.shared-roles`; it is a git checkout that the CLI refreshes.
- Use `--dry-run` first wherever a command offers it.
- Ask before anything that costs money, deletes data or changes production.
- Respect the user's existing customizations: do not regenerate a project to
  "fix" it; update it with `startup template update`.
- If a command fails, read its message — the CLI names the missing option,
  prerequisite or next step — and fix that before retrying.

## KPI-capable application templates

Templates with `kpis: true` request the shared authentication and KPI roles at
bootstrap. The CLI checks the owner's deployment copy, pins its role revision
and checksum, generates a stable public website UUID, and encrypts
`kpis_db_password`, `kpis_app_secret` and `kpis_admin_password`. Resuming a
configured project preserves them. No analytics credentials belong in Copier
answers. Existing projects must explicitly enable `kpis_enabled` and approve
production deployment. Disabling tracking preserves analytics data.

Auth0 setup accepts the shared `oauth2_proxy_enabled` setting while preserving
`oauth_enabled` for legacy project-owned roles.

Kubernetes access uses an on-demand SSH tunnel by default. Keep the CLI installed and use an unlocked SSH agent or a persistent identity file; never persist a decrypted deployment key for reconnecting. After verifying all attached startup contexts, the cluster owner can set `firewall_api_source_ips: []`, preview `startup ansible firewall --dry-run`, then apply with `--execute`. Check SSH, Kubernetes and public HTTPS after the change. `startup ansible kubeconfig --direct` explicitly opts out of tunnels.

For Kubernetes diagnosis, use `startup cluster inspect --context <context>`.
Never dump kubeconfigs, `~/.kube/startup` files, raw SSH responses, private keys,
or credential-helper output into logs. The helper's ExecCredential stdout is
only for Kubernetes clients. Managed metadata contains no client private keys;
credentials are fetched over SSH when needed, and legacy embedded credentials
are removed on the next use. Explicit `--direct` exports remain secret files.
For an exposed administrator certificate, a new key alone does not revoke the
old certificate. With owner authorization and verified application backups,
`startup cluster rotate-client-ca --context <context>` previews single-node
embedded-etcd recovery; `--execute --backup-confirmed` replaces that cluster's
client CA, renews internal clients and restarts K3s. It must verify new access and
old-certificate rejection. Refresh other saved copies with `startup cluster connect`.
Multi-node recovery requires a separate coordinated procedure.

## Service lint contract

Services expose `./make.sh format` (writes fixes) and `./make.sh lint` (checks
only); CI calls only `lint`. After changing a `make.sh`, `pyproject.toml`,
`mise.toml` or a service workflow, run `startup lint-contract --project-dir
<project>` and fix what it reports rather than weakening the check. Then run
`./make.sh lint` itself; the contract check does not run the tools.

## Public legal information and analytics

Compatible templates ship public `site-policy.json` configuration and legal pages.
Before launch, run `startup doctor --project-dir <project>` and review the actual
providers, purposes, legal bases, retention, transfers and rights with the owner.
Bootstrap can take `--site-policy <reviewed-public-json>`; this contains public
operator data, never secrets. Do not invent an address or claim that a passing
configuration check establishes compliance. Optional analytics requires review
and opt-in; use the locally bundled CookieConsent, with no extra account.
When adding tracking or external services, update disclosures, consent categories
and revision, and test no collection before acceptance or after withdrawal.

### Required onboarding before public launch

When creating any startup for a user, include legal setup in onboarding before
public launch: collect only missing, publication-approved operator name, postal
address and contact details, and prepare a privacy notice matching the actual
hosting, login, analytics and other data processing. Generic template text is a
draft, not a completed notice. Ask for missing details together; never infer a
private address or reuse another operator's information. Keep optional analytics
disabled until disclosures are completed and reviewed. Track missing information
explicitly and do not describe a startup as ready for public launch while this
work is outstanding. This applies to portfolio startups and external users,
including pitch sites even when their template has no built-in legal pages.
Use supported site-policy configuration and checks where available; otherwise
add the required project pages and record the gap. No extra consent-service
account is required by the standard workflow.


## Factory workspaces

The guided installer runs `startup factory onboard` to create and set up the
owner's Factory before bootstrap. For a workspace without a startup, use
`startup factory init --project-dir <folder> --setup`. The CLI pins the public
Factory template release. Setup checks tools before creating Factory files and installs missing workspace tools with Homebrew
when available and uses mise to install runtimes and clone public tooling.
Without Homebrew, follow the printed prerequisites and rerun the same folder.
Retries preserve owner files; template updates remain a separate reviewed step.

For reusable improvements from a Factory, follow its `CONTRIBUTING.md` and open
a PR in the public template recorded in `.copier-answers.yml`. After merge and
release, other Factory owners can adopt the change with `startup template update`.

After an error or interruption, run `startup factory status` to recover the
saved path and inspect actual files. Continue with `startup factory init --resume`,
or `startup factory onboard --resume` to proceed into the first-startup wizard.
Add `--project-dir <folder>` to select an earlier Factory. Resume restores saved
public options, preserves owner files and rechecks setup commands. Do not delete
a partial folder. Progress is stored locally outside the repository, without
credentials or raw errors; it does not establish a live startup deployment.

Run bootstrap from inside the Factory to use `projects/startups` automatically.
Created Git repositories are registered in `projects.yaml`, including after a
partial bootstrap. Do not invent `deployed`, `url` or `kubectl_context` values;
verify their live state first. To register an existing startup cloned into this
folder, use `startup factory register projects/startups/<name>`. Manage discovery and feature runs in Factory Hub.

The Factory is its own Git repository; setup makes the first commit. Onboarding
offers a private GitHub backup; `startup factory init --github --project-dir
<folder>` offers it later, and asks before committing a Factory created without
Git. Registration commits `projects.yaml` and pushes when a remote exists. Never
make a Factory repository public: it holds the owner's portfolio.

### Factory folder selection

Outside a Factory, bootstrap also finds completed saved workspaces and Factories
immediately under `~/Projects`, including older workspaces without a marker.
A single match becomes the suggested parent folder; multiple matches offer a
choice. With `--yes`, multiple matches require an explicit `--output-dir` or
running inside the intended Factory. An explicit output folder always wins.
Factory onboarding and bootstrap folder prompts support Tab completion, including
home-directory shorthand (`~`) and spaces. The project path is shown before setup.
