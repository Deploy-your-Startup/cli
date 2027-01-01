# Deploy Your Startup

**Your code. Your servers. Ready to ship.**

The `startup` CLI takes you from a project template to a live application in your
own GitHub and cloud accounts. Reuse the same workflow for your next startup:
project creation, encrypted secrets, infrastructure, deployment and updates.

Generated projects are ready for coding agents from the first commit, with
`AGENTS.md`, predictable service commands and automated checks. Code and
infrastructure stay in your accounts, where you can inspect and change them.
Shared deployment workflows use service commands so applications can bring their
own stack.

**Harness Engineering for startups: Speed, Control and Scalability.**
Build quickly with reusable agent instructions, tools and automated checks,
while keeping ownership and room to grow.

[Website](https://deploy-your-startup.com) ·
[Get started](https://deploy-your-startup.com/get-started) ·
[Report an issue](https://github.com/Deploy-your-Startup/cli/issues)

## Hetzner Inference

From a project with an Ansible Vault and a read/write Hetzner Cloud API token
for the selected environment:

```bash
startup hetzner inference setup --environment production \
  --name sample-app-production --cost-cap 1.00
```

Add `--dry-run` to preview. The command creates a token with a monthly cap in
EUR before VAT and stores the key as `backend_hetzner_inference_token` in the
environment's Vault. Run it again with the same name to check or update the
cap. See the [deployment example](https://github.com/Deploy-your-Startup/deploy#hetzner-inference-for-a-backend)
to pass the key to your application.

## Your first startup

Start on macOS with Git and a GitHub account. Server access, browser automation
and provider credentials are needed only after choosing a project and target.
Servers and domains are billed by your providers.

```bash
curl -fsSL https://deploy-your-startup.com/install.sh | bash -s -- --onboard
```

Start Docker with Compose 2.24.4 or newer. The installer connects GitHub,
sets up your portfolio and opens the local Hub. Choose a model in the browser.
In the terminal, enter a domain you own to deploy Django, FastAPI and Postgres
on the least expensive available compatible EU Hetzner server. The first
domain label becomes the repository name. Check the owner and price before
approving. Enter `custom` for the full wizard or press Enter to deploy later.
The CLI checks GitHub Actions, DNS, TLS and application health.

`startup --version` prints the installed release (`startup 0.1.47`), so scripts
such as a Factory's `init.sh` can require a minimum CLI.

The custom wizard asks for the startup name, template (Django/FastAPI,
Vue with Django/FastAPI, Astro, Vue with NestJS, or Vue + Django Compact),
then the parent folder and deployment target. Compact keeps Vue with TanStack Query
in `frontend/` alongside `backend/`. Vite builds the UI into the Django image. PostgreSQL runs separately.
Select it with `--template https://github.com/Deploy-your-Startup/vue-django-compact-template.git` for scripted setup.
Server applications offer Hetzner or your existing server (BYOS); Astro uses
Cloudflare Pages. Only then does it ask for domain/provider settings and show
the signed-in GitHub account and proposed repository for confirmation. Decline
that account to sign in again through `gh auth login`; environment tokens must
be changed in the environment instead. An explicit `--github-username` keeps
its owner/organization without an account prompt. Finally, approve the launch
plan before any project resources are created. Extra domains and error tracking
remain optional. Explicit `--kind`, `--provider`, `--template` and
`--template-version` options still support scripted setup; `--kind fullstack`
keeps the Django/FastAPI default and skips the stack picker.

See [the onboarding flow and rollout](docs/onboarding-flow.md). The website must
publish its companion installer only after a CLI release containing this flow;
merging this CLI change alone does not update the public installer.

Onboarding uses the installer's muted blue, short numbered steps and a compact
project summary. Detailed command logs remain visible. Interactive terminals
show a brief launch animation once, before questions. Set
`STARTUP_NO_ANIMATION=1` to disable motion while keeping color; CI also disables
motion. Redirected output, `TERM=dumb` and `NO_COLOR` use plain output. See the
[terminal design reference](docs/terminal-design.md) for the palette and fallbacks.
Each CLI release bootstraps a tested release of the default application
template; the launch plan shows which one.

If Git is missing, run `xcode-select --install` first. The terminal explains any
missing prerequisites. To resume the wizard after installation:

```bash
startup doctor
startup bootstrap
```

`startup doctor` marks satisfied prerequisites with a brand-blue `✓` and missing ones
with a red `✗ Missing:` followed by the requirement and available setup guidance.
Redirected output keeps the symbols without terminal color codes.

`startup doctor` checks CLI/GitHub setup and the Factory tools `mise` and `yq`.
It prints an installation command for missing tools without installing anything.
It does not require a server, an SSH key, a cloud account or Chrome. Use `startup doctor --provider hetzner` or
`startup doctor --provider byos` for target-specific checks. Custom public keys
can be supplied to both doctor and bootstrap with `--ssh-public-key ~/.ssh/work.pub`.
This is your **server-access public key**, separate from GitHub authentication and
the generated CI deploy key. Bootstrap validates it before creating resources for
a new project. For BYOS, its private counterpart must be available through your
normal SSH configuration or agent. Create a key with `ssh-keygen -t rsa -b 4096` if
needed; existing keys are never overwritten.

Server templates include Postgres and HTTPS on k3s in your own accounts.
Templates that ask for `deploy_repository` call `Deploy-your-Startup/deploy`
directly; bootstrap pins the generated project to its latest release, or to
`--deployment-ref`. BYOS uses a domain you
already own and does not ask for a Hetzner account. Register a domain separately
with your preferred registrar if needed. Advanced options remain available
through `startup bootstrap --help`.

Template versions without that answer call a per-owner `deploy-your-startup`
copy, which bootstrap creates with `startup sync` and otherwise preserves. If
your account already has that copy, preview
`startup sync --source-version v0.1.7 --dry-run`, review it, then run
`startup sync --source-version v0.1.7` before generating such a startup.
Those templates require that release's optional E2E workflow input. Sync
preserves existing application pins; advance those only after review, and move
the project to `Deploy-your-Startup/deploy` with `startup migrate deploy`.

Before provisioning, full-stack Hetzner bootstrap shows the planned resources and
a monthly estimate including VAT from your project’s Hetzner pricing. Confirm
the estimate to continue; the default is No. `--yes` accepts the estimate. Add
`--max-monthly-cost <amount>` to enforce a gross monthly cap in the displayed
currency; bootstrap stops if the estimate exceeds it or pricing is unavailable.
Without a cap, unavailable pricing requires interactive confirmation or `--yes`.
For a fresh single-node Hetzner project, `--cheapest-available` compares
available shared x86 plans with at least 2 vCPUs and 4 GB RAM in the EU.
It ranks plans by the gross server and primary IPv4 price and saves the
selection after cost approval. A configured server plan is kept on resume.
Domain registration is billed yearly; the CLI shows Hetzner's price before
the order is placed. Shared-cluster attachments create no infrastructure
and skip this preview.

Full-stack Hetzner bootstrap requests deployment, prints the required DNS A
record once the server exists, and verifies the latest Actions runs, DNS, TLS
and `/api/health`. It waits up to 900 seconds by default. Failed or unfinished
checks return a nonzero exit code while preserving the configured project.
Correct the DNS record at its authoritative provider, then repeat only the
read-only verification:

```bash
startup verify --working-directory ./my-startup --timeout 900
```

Use `--verify-timeout <seconds>` to adjust bootstrap's wait, or `--no-verify` to
request deployment in the background. Background setup is not proof that the
site is live. For BYOS or custom infrastructure, pass `--server-ip <IPv4>` to
verification; a custom application can use `--health-path` for an endpoint
returning HTTP 200 with `{"status":"ok"}`. For local development, follow the
generated project's README.

### Test a local server over HTTPS

Start your development server, install [cloudflared](https://developers.cloudflare.com/tunnel/downloads/)
(`brew install cloudflared` on macOS), then run:

```bash
startup tunnel --url http://localhost:8000
```

The command prints `HTTPS URL: https://….trycloudflare.com` after cloudflared
reports a connected tunnel. Use that URL as your iOS app's development API base
URL, keeping any API path your app requires. Make a request from the device to
verify end-to-end access. The connection uses a publicly trusted HTTPS certificate;
no local certificate installation or iOS App Transport Security exception is needed.

**Anyone with the URL can reach your service.** Use test data and application
authentication; HTTPS is not access control. Requests pass through Cloudflare.
Do not expose admin/debug interfaces or production credentials. The CLI checks
that the loopback port is reachable, not that the application is secure or healthy.
Only HTTP(S) loopback origins are accepted, without URL credentials, query
parameters or fragments. Existing cloudflared configuration and `TUNNEL_*`
environment settings are not reused; no account, DNS or deployment changes occur.

Keep the command running; Ctrl+C stops its cloudflared process. The temporary
hostname changes each run, needs no Cloudflare account or domain, has no uptime
guarantee and does not support SSE (Server-Sent Events). Quick Tunnels allow up
to 200 in-flight requests. Use `--startup-timeout 120` on slow networks. Stable
hostnames, named tunnels and Cloudflare Access setup are outside this command's scope.

If your backend rejects the hostname, explicitly allow the generated host in
development settings. Browser clients may also need reviewed CSRF trusted origins,
CORS settings and secure-cookie/proxy configuration; native iOS HTTP clients do
not use browser CORS. Keep those changes development-only—do not disable host,
CSRF or authentication checks globally. OAuth providers with fixed callback URLs
may require a stable named tunnel instead.

For iOS apps that load the site in a `WKWebView`, check
[App-Bound Domains](https://webkit.org/blog/10882/app-bound-domains/).
When the app uses `WKAppBoundDomains` and
`WKWebViewConfiguration.limitsNavigationsToAppBoundDomains = true`, the tunnel
hostname must be covered by the app's configured domains; otherwise navigation
fails with “App-bound domain failure” even though HTTPS is valid. Because Quick
Tunnel hostnames change each run, you may need to update the development app's
`Info.plist` and rebuild for each new hostname, or use a stable hostname outside
this command's scope. Keep development domains separate from production
restrictions. This requirement does not apply to native API calls via `URLSession`.

### Bring your own server

BYOS bootstrap installs the deploy SSH key using your existing server access
before pushing. If SSH access fails, setup stops with a repair command; rerun
bootstrap after restoring access. GitHub Actions performs server setup (including
k3s), builds and deploys the application. Local `make.sh setup`, `infrastructure`
and `deploy` commands are not required for this bootstrap path. Follow the Actions
link, point the domain at your server, and verify DNS and HTTPS.

### Landing page on Cloudflare Pages

Browser setup for Hetzner Cloud/KonsoleH, Cloudflare and Auth0 prefers installed
Google Chrome and falls back to Playwright-managed, version-matched Chromium.
Missing Chromium is downloaded on first use using the CLI's own runtime; network
access and a writable Playwright cache are required. `startup doctor` is read-only
and never downloads a browser.

Set `STARTUP_BROWSER=chromium` to force managed Chromium, or
`STARTUP_BROWSER=chrome` to require Chrome explicitly for macOS Apple Passwords
(Chrome and the extension must be installed/configured). The default is `auto`.
Chrome and Chromium keep separate profiles; Hetzner Cloud and KonsoleH share
the selected browser's profile. Auth0 verification never persists login state.

Cloudflare uses a dedicated persistent profile and `playwright-stealth`.
Complete sign-in and any Cloudflare checks in
the browser; setup waits for the rendered **User API Tokens** dashboard before
continuing. Stealth does not guarantee acceptance by Cloudflare. If browser
setup stays blocked, choose **Paste an existing token** in the wizard and enter
the token at the hidden prompt.

Validate an idea before building the application: the pitch template creates a
static [Astro](https://astro.build) landing page that deploys to Cloudflare Pages
on every push to `main`. It needs a GitHub account, a free Cloudflare account and
a domain; no server is created. This flow requires CLI `v0.1.6` or later.

```bash
startup bootstrap --kind pitch
```

The wizard opens the Cloudflare dashboard and asks for an API token with these
account permissions: **Cloudflare Pages: Edit**, **Account Settings: Read** and
**Zone: Edit**. Cloudflare then has to serve DNS for the domain:

- A subdomain of a zone already on Cloudflare needs no further changes.
- A domain registered with Hetzner gets its nameservers switched in KonsoleH.
- A domain at another registrar: set the displayed Cloudflare nameservers there.
- Without a domain, the wizard opens Hetzner domain registration for you to
  review and confirm.

Bootstrap renders the
[pitch template](https://github.com/Deploy-your-Startup/pitch-template), creates
the private GitHub repository, stores the Cloudflare token and account ID as
repository secrets, pushes the code and connects the domain and its `www` subdomain to the
Pages project. Nameserver changes can take a while to propagate; verify the site
over HTTPS once the Actions run has finished. Edit `frontend/src/pages/index.astro`
and run `./make.sh run` to work on the page locally.

Before making the repository public, switch its visibility and run the same
`startup bootstrap` command again. It moves the Cloudflare secrets into a
`production` environment that only `main` can deploy to, removes the repository
copies and requires approval before workflows from fork pull requests run. The
deploy workflow uses that environment in public repositories; GitHub's free
plan offers environments for public repositories only.
## Use the CLI from a coding agent

The CLI ships an agent skill that teaches Claude Code, Codex and OpenCode how
to install, set up and operate `startup`: bootstrap, deployment verification,
secrets and updates, including when to ask before costly or destructive steps.
Install it for every agent found in your home directory:

```bash
startup skills install
```

Use `--agent claude|codex|opencode` to choose agents and `--dry-run` to preview
the paths. Re-run it after updating the CLI so the skill matches your version.
Then start a new agent session and ask it, for example, to launch a landing page
for your domain.

Without the CLI installed yet, add the same skill with a skill installer or as a
Claude Code plugin:

```bash
npx skills add Deploy-your-Startup/cli --skill deploy-your-startup
```

```text
/plugin marketplace add Deploy-your-Startup/cli
/plugin install deploy-your-startup@deploy-your-startup
```

The agent offers the official installer when `startup` is missing.

## Update or remove the CLI

Run the installer again to install the currently published CLI release:

```bash
curl -fsSL https://deploy-your-startup.com/install.sh | bash
```

This updates the CLI only. Use `startup update` to move a project to newer
shared deployment workflows and roles, and `startup template update` for
application template changes.

To remove the managed CLI installation:

```bash
curl -fsSL https://deploy-your-startup.com/uninstall.sh | bash
```

Removal asks for confirmation and preserves projects, stored Vault passwords and
cloud resources. Servers continue running and billing until you remove them
separately. Installations made directly with uv are managed with `uv tool uninstall deploy-your-startup-cli`; the website uninstaller handles its own installations.

## Startup Factory commands

Use `startup factory` to manage a portfolio of startups or work with one
startup's skills and actions. For guided setup, start with `startup factory onboard`.
If you already have a startup checkout and want to inspect its skills, go
straight to its Git root and run `startup factory skills list`.

| Command | When to use it | Where to run it |
| --- | --- | --- |
| `startup factory onboard` | Set up or reopen the workspace and launch the Hub when available. | Choose a folder when prompted or pass `--project-dir`. |
| `startup factory init` | Create just the workspace or resume setup with `--resume`. | Pass `--project-dir` to choose a folder. |
| `startup factory remote up --dry-run` | Plan a [private Hub deployment](docs/remote-factory.md#deploy-a-prepared-private-project) with the shared role. | Project root |
| `startup factory remote install --host factory-test --dry-run` | Check a [private k3s Hub pilot](docs/remote-factory.md) for synthetic data. | Anywhere |
| `startup factory channels list` | [Connect and check a channel adapter](docs/factory-channels.md). | Local Hub host. |
| `startup factory runs list` | Read the local Hub's orders, those waiting for you first. `runs show ID` adds stations and visits. Both take `--json`. | Portfolio root or local Hub host. |
| `startup factory status` | Inspect saved setup progress and files. | Anywhere. Defaults to the latest saved workspace. |
| `startup factory register projects/startups/my-app` | Add an existing Git checkout with a GitHub origin to the registry. | Run this example from the portfolio root. |
| `startup factory skills list` | See required and optional packages, then use `activate` or `read` to inspect one. | Startup Git root. |
| `startup factory actions list` | See allowed actions, then use `run` to execute a reviewed command locally. | Startup Git root. |

For local commands, `factory-interface.yaml` declares packages and commands.
The CLI also accepts the earlier name `startup-interface.yaml`. Keep one file.
`factory.yaml` selects which ones a station can use. Append `--station implement`
to inspect implementation instead of the default `specify` station. Local
commands work without a running Hub. Use the Hub to manage orders and approvals.

See [workspace setup](#your-startup-factory), [Hub setup and registration](#local-startup-factory-hub),
[local examples](#use-project-skills-locally) and
[ADR 0002](docs/adr/0002-factory-cli-responsibilities.md).

## Use project skills locally

From the startup Git root, commit `factory.yaml`, `factory-interface.yaml`
and your skill package first. Git and uv fetch the pinned Factory engine and
Python dependencies on first use. No running Hub or Windmill service is required.

```sh
startup factory skills list
startup factory skills activate grill-me
startup factory skills read grill-me references/export.md
startup factory actions list
startup factory actions run scripts.policy
startup factory skills list --station implement
```

Replace the example IDs with entries from the list. The default station is
`specify`. Both `grill-me` and `skills.grill-me` select the same package.
Each invocation prints JSON independently. Reads use HEAD. Review commands
before running them. Actions execute trusted code in the working tree with
your local permissions and return its exit status. They grant no approval.
Use `startup skills` for installing general coding agent instructions.

## Working with coding agents

Open the generated repository in your coding agent and let it read `AGENTS.md`.
The project supplies service commands for local development, linting and tests;
its workflows use the same commands. Describe the application you want, review
the changes and run the relevant checks before deploying.

The CLI also accepts explicit bootstrap options for automation. See
`startup bootstrap --help` for project name, domain, provider, template and
optional authentication settings. `--yes` requires the necessary answers up
front; browser account setup may still require a person to sign in.

## Commands

| Command | Purpose |
|---|---|
| [`startup factory`](#startup-factory-commands) | Manage a Factory workspace and use project skills and actions locally |
| `startup doctor` | Check local first-deploy prerequisites |
| `startup evidence upload --pr <url> <image>...` | Push PR review screenshots to the private `evidence_repo` from the Factory `projects.yaml` (created on first use) and print Markdown links |
| `startup lint-contract` | Check a project's `make.sh` format/lint contract and CI lint gate |
| `startup bootstrap` | Create a project with guided account and deployment setup |
| `startup ansible` | Provision, deploy, back up, restore and upgrade infrastructure |
| `startup secrets` | Manage encrypted project configuration |
| `startup update` | Move one project to a release of the shared workflows and roles |
| `startup migrate deploy` | Move a project from an owner copy to `Deploy-your-Startup/deploy` once |
| `startup sync` | Legacy: keep a per-owner `deploy-your-startup` copy current |
| `startup template` | Adopt and update application templates with Copier |
| `startup auth0` | Configure and validate optional application login |
| `startup sentry` | Configure optional error tracking with Sentry |
| `startup hetzner` | Set up Hetzner projects, tokens and domains through a browser |
| `startup deploy` | Create a repository from a GitHub template |

Use `startup <command> --help` to inspect options. The guided bootstrap is the
complete first-deploy flow; lower-level repository creation is also available
through `startup deploy create --repo-name my-startup`.

Before registering a domain, check it without opening a browser or placing an order:

```bash
startup hetzner domain-check example.com
```

The command checks DENIC WHOIS for `.de` and IANA-discovered RDAP for other
registrable domains. Exit codes are **0** free, **1** registered and **2**
unknown/error. Hetzner's public TLD feed supplies a standard annual registration
estimate in EUR, including 19% German VAT. Renewal prices are unknown because
the feed does not list them separately; premium domains and your tax location
may change the final price. If prices cannot be read, Hetzner shows them before
you confirm the order. Bootstrap checks before buying and asks before opening
registration; an availability check does not reserve the domain.

To register a domain, sign in to Hetzner in the browser that opens:

```bash
startup hetzner domain example.com --contact-email owner@example.com
```

The command selects an existing Hetzner contact as domain owner: the only one,
the one matching `--contact-email`, or the one you choose in the terminal. It
never creates contacts; create one in the browser if none exists. It then shows
Hetzner's order summary with owner and price. An interactive terminal asks
before the binding order (default No). Without a terminal, `--confirm-order`
accepts Hetzner's terms and places the order; otherwise the command waits until
you order in the browser. `startup bootstrap --buy-domain` accepts the same
choices as `--domain-contact` and `--confirm-domain-order`, including when
attaching to a shared cluster.

## Deploy and operate

Run from your generated project's root. Local commands retrieve the project's
Vault password from the configured backend (macOS Keychain or 1Password, see
[Manage secrets](#manage-secrets)) when `--vault-password` is omitted.

```bash
startup ansible deploy --working-directory deployment --environment production --service backend
startup ansible kubeconfig --working-directory deployment --environment production
startup ansible backup --working-directory deployment --environment production
startup ansible update-vms --working-directory deployment --environment production
```

### Kubernetes access over SSH

`startup ansible kubeconfig` configures an automatic SSH tunnel by default.
Continue using `kubectl` and `k9s` normally: their kubeconfig credential helper
starts the local tunnel on demand, including after a reboot. SSH must work
without a password prompt, using your SSH agent/config or `--ssh-identity`.
An encrypted key must be unlocked in your agent. The CLI does not save Vault
passwords or decrypted deployment SSH keys for reconnecting.

To migrate an existing context or connect directly to a known master:

```bash
startup cluster connect --context my-startup-production --host 203.0.113.10 --namespace my-startup
kubectl --context my-startup-production get pods
k9s --context my-startup-production
```

Verify the server's SSH host key before connecting. `cluster connect` preserves
other contexts and the selected context; an existing namespace is retained
unless `--namespace` is supplied. Each context has its own loopback port and
owner-readable connection metadata under `~/.kube/startup`. Client certificates
and private keys are fetched over SSH when Kubernetes needs them and are not
stored in those metadata files. Existing metadata containing credentials is
automatically cleaned on its next use. Keep the CLI installed:
the kubeconfig calls the Python environment that configured it. Re-run connect
after moving or replacing that installation. `--ssh-port` and `--identity-file`
support custom SSH setups; `--kubeconfig` selects a single configuration file.

Kubernetes CA and hostname verification remain enabled through the tunnel.
Clients check the tunnel when credentials refresh (every 20 seconds); a network
interruption can briefly interrupt watches or exec sessions. New client
processes reconnect automatically. An idle tunnel exits after two minutes.
Use `startup ansible kubeconfig --direct` for an explicitly configured direct
or private-network API endpoint instead.

For diagnostics, use `startup cluster inspect --context my-startup-production`.
It only emits allowed connection fields. Do not dump kubeconfigs, tunnel files,
raw SSH responses, or credential-helper output into logs. The exec helper's
credential output is reserved for Kubernetes clients. Explicit `--direct`
kubeconfigs still contain credentials and must be treated as secrets.

If an administrator client certificate is exposed, importing a new certificate
does not revoke the old one: Kubernetes has no individual certificate revocation.
For a single-node K3s cluster using embedded etcd and the default data directory,
preview recovery with:

```bash
startup cluster rotate-client-ca --context my-startup-production
```

After owner authorization and verification of application backups, add
`--execute --backup-confirmed`. This saves an etcd snapshot and protected PKI
recovery files on the server, replaces only client-CA trust, renews the affected
internal client certificates and restarts K3s. Some internal serving certificates
are renewed together with their client certificates; server, etcd, request-header
and service-account trust are preserved. The command requires new administrator
access to succeed and the previous certificate to be rejected before reporting
success. Other saved administrator copies for this cluster must be refreshed
with `startup cluster connect`; multi-node recovery needs a coordinated procedure.

After verifying SSH access for every startup on a cluster, set
`firewall_api_source_ips: []` in the owner's production group vars. Preview and
apply only the pinned firewall role:

```bash
startup ansible firewall --working-directory deployment --dry-run
startup ansible firewall --working-directory deployment --execute
startup ansible firewall --working-directory deployment --inspect
```

This keeps the role's website, SSH and cluster-internal rules while removing
the administrator API allowlist. It does not provision or upgrade servers.
Only the cluster owner can apply the shared firewall. Verify SSH, Kubernetes
and public HTTPS again after applying it. Existing tunnels do not themselves
remove an old public API firewall rule.

For restore, verify the backup artifacts and explicitly confirm with `--yes`.
Without an explicit backup directory, the CLI selects the latest matching
database and media artifacts under `~/Backups/<project>`; use `--backup-dir`,
`--db-file` or `--media-file` to choose the files you intend to restore. Inspect
`startup ansible restore --help` before overwriting existing data.

Back up before cluster upgrades. Use `startup ansible k3s-upgrade` or
`startup ansible cert-manager-upgrade` with the project's working directory and
production environment. Review the selected target version before running them.

## Deploy several startups to one cluster

The CLI pins a tested Django template with shared-cluster support. Create one cluster
owner with `startup bootstrap --kind fullstack --provider hetzner --shared-cluster`.
This provisions infrastructure in your account and puts the owner's application
in its own namespace. Verify Actions, DNS and HTTPS before attaching another
startup. Cluster failures and upgrades affect every application using it.

For Vue, select `--template https://github.com/Deploy-your-Startup/vue-django-template.git`;
the CLI selects its tested release by default. Older templates without shared-cluster support are
rejected before account or server setup.

From the owner's project, export its public connection settings:

```bash
startup cluster export --working-directory deployment --output ../cluster-connection.yml
```

Create another project with its own domain and repository:

```bash
startup bootstrap --yes --kind fullstack \
  --cluster ../cluster-connection.yml \
  --project-name second-startup --base-domain second.example.com --without-auth
```

Point the second domain at the same cluster ingress. With `--buy-domain`, the
attached startup instead gets its own Hetzner project used only for DNS: its
token is stored in the startup's Vault, and bootstrap creates the zone and A
records through the shared `hetzner-dns` role before ordering the domain. Later
DNS changes run with `startup ansible dns --working-directory deployment
--environment production`, which provisions nothing. Its Vault, deployment SSH
key, namespace, database and media volumes are independent. Deploy normally with
`startup ansible deploy`; cluster provisioning, package updates, Ubuntu release upgrades and cluster
upgrades must run from the owner project. Attached projects cannot perform these
operations through the CLI. No additional server is provisioned by attachment.

This mode currently requires public SSH access and mutually trusted projects
managed by the same operator. Deployment keys have administrative server access;
it is not a security boundary between independent customers. The default k3s
network-policy controller must remain enabled. Each namespace receives resource
defaults, quotas and a network policy allowing its own pods, ingress from
`kube-system`, DNS and public IPv4 destinations. Private external dependencies
need an explicitly reviewed network-policy change. Quotas limit scheduling and
container budgets; they do not reserve capacity or limit hostPath disk usage.

Postgres and media remain pinned to their data node. Adding workers does not
provide storage failover. Review quotas for your workload and take separately
verified backups for every startup before shared infrastructure changes. A
public descriptor contains addresses and identity, never credentials; regenerate
it at a new path after changing nodes. Existing startups keep their current
namespace and infrastructure unless explicitly migrated with backup/restore.

For reviewing an unpublished shared deployment branch, use
`--deployment-ref <reviewed-ref>` during bootstrap with a template supporting
`deploy_ref`. The generated workflows and initial local shared-role checkout use that ref;
an explicit local role pin remains authoritative.

### SSH hardening

`startup ssh` allows only key logins and hybrid post-quantum key exchange on the
project's servers. It needs no change to the project or its deployment release.

```bash
startup ssh status
startup ssh harden
startup ssh harden --execute
```

`status` and `harden` without `--execute` change nothing. Run them from the
project root; for a shared cluster, from the owner's project. Before the change,
your SSH access and the project's deploy key must both log in with a hybrid key
exchange. Servers are then changed one at a time:

1. The server schedules its own rollback (`--rollback-seconds`, 300 by default).
2. The new policy is validated and loaded.
3. Your access and the deploy key log in again over new connections.
4. Only then is the rollback cancelled. If you lose the connection, the server
   restores its previous policy without you.

Repeating the command is safe. `startup ssh harden --revert --execute` removes
the policy. Anyone who logs in with a password, or with an OpenSSH client older
than 9.0, loses access, including people the command cannot check. Keep the
provider console available and run a deployment afterwards. `harden` does not
replace any keys.

#### Login keys

Give every computer its own key instead of copying a private key. Run the
commands from a computer that already has access; all of them preview first.

```bash
startup ssh keys
startup ssh add-key ~/Downloads/new-computer.pub --execute
startup ssh rotate-ci --execute
startup ssh remove-key SHA256:… --execute
```

`rotate-ci` installs and tests a new deploy key before it replaces
`deployment/ci_ssh_key` in the vault. The previous key stays valid: commit, push
and wait for a successful deployment before removing it. `remove-key` refuses a
key that logged in during the last 24 hours (`--unused-hours`) and restores it
automatically unless fresh logins succeed.

Hybrid login keys combine ML-DSA with Ed25519. Servers, computers and the CI
runner need OpenSSH 10.6; `startup ssh status` shows whether your servers are
ready and whether their distribution offers it. Until then the commands refuse
them. Once everything is ready:

1. Create a key on each computer with `ssh-keygen -t mldsa44-ed25519`, install it
   with `add-key` and log in with it.
2. Run `startup ssh rotate-ci --type hybrid --runner-confirmed --execute`, commit,
   push and deploy.
3. Remove the previous keys with `remove-key`.

Hybrid keys are not written to `group_vars/all.yml`, because that list is
uploaded to the provider. Add them again after creating a server.

### Ubuntu LTS release upgrades

`update-vms` updates packages within the installed Ubuntu release. Use
`os-upgrade` for a consecutive LTS release upgrade. Preview is the default:

```bash
startup ansible os-upgrade --working-directory deployment --environment production --target-version 26.04 --dry-run
```

The command requires the release upgrader installed on each node, `Prompt=lts`
in `/etc/update-manager/release-upgrades`, and a pinned shared deployment release
containing `os-upgrade-playbook.yml`. After syncing such a release, use
`startup ansible pin --working-directory deployment --version <synced-commit-sha>`
and review and commit both role pin files. Sync alone does not move an existing
immutable project pin.

Execution requires a healthy k3s cluster, a target offered by Ubuntu and a
reviewed path in the shared role policy. The initial policy is 24.04 → 26.04.
Preview can inspect future LTS targets; execution remains blocked until their
paths are reviewed. Local integration tests use disposable Ubuntu nodes and
simulate release upgrades, kernel reboots and k3s; they do not establish live
26.04 compatibility. Qualify the upgrade on a disposable deployment matching
your production setup before upgrading production.

Verify database, media and cluster backups plus a VM recovery route, then run:

```bash
startup ansible os-upgrade --working-directory deployment --environment production --target-version 26.04 --execute --backup-confirmed --health-url https://app.example.com/health
```

Repeat `--health-url` for additional applications. Checks require HTTPS with a
valid certificate and HTTP 200 without redirects, before changes and after
each node. `--limit` accepts a single hostname, inventory group or glob and
restricts the selected environment. Nodes are upgraded one at a time; each
must pass package, k3s, workload and application checks before the next starts.
Multi-node clusters are drained without forcing eviction or deleting local
pod data. Single-node clusters incur downtime during upgrade and reboot.

If the controller disconnects, rerun the same command. The driver waits for an
active upgrade and verifies completed nodes rather than upgrading them again.
A failed node stops the fleet; it may remain cordoned. Inspect
`/var/lib/startup/os-upgrade/upgrade.log`, `result.json` and
`/var/log/dist-upgrade` through your server console before recovery. A failed
or interrupted node-side upgrade requires operator recovery; the command does
not retry it or roll it back automatically. Use the verified VM recovery route
when necessary, and uncordon a node only after it is healthy.

## Manage secrets

Run from the generated project's root. Each project's Vault password is
stored as `VAULT_PASSWORD_<PROJECT>` (for example `VAULT_PASSWORD_EXAMPLE_APP`)
in the computer's password backend; omit `-p` to retrieve it.

- **macOS Keychain** (default): bootstrap stores the password in Keychain and
  waits until you have also saved it in your password manager under the same
  name. On another Mac, the first command that needs the password asks for that
  copy, checks it against the project's Vault and stores it in that Mac's
  Keychain.
- **1Password**: bootstrap stores the password as a Password item in a
  1Password vault, so every computer signed in to that account can deploy. It
  needs the [1Password CLI](https://www.1password.dev/cli/) with the desktop app
  integration turned on (Settings → Developer → Integrate with 1Password CLI);
  each read is approved in the 1Password app.

Bootstrap offers 1Password once when `op` is signed in. Change the choice for
this computer at any time; `STARTUP_VAULT_BACKEND=keychain|1password` overrides
it for a single run:

```bash
startup config set vault-backend 1password --op-vault Startups
startup config show
startup secrets copy-password -r . --from keychain
```

The setting lives in `~/.config/startup/config.toml` and holds no secrets.
`copy-password` checks the password against the project's Vault before it
writes it and leaves the source entry in place. Preview secret changes first:

```bash
startup secrets list-vaults --repo deployment
startup secrets update -r deployment --field-random backend_db_password --dry-run
```

Review the encrypted preview in `dry-run-output/`, then repeat without
`--dry-run` to apply it. Coordinate changes with the affected service: updating
a Vault field alone does not change a running database's password.

For a supplied inline secret, keep the value out of shell history and process
arguments: omit `--value`, or pass `-` as the value of `--field-set`. In a
terminal the CLI asks for the value twice at a hidden prompt; when stdin is
piped, it reads the value from stdin instead:

```bash
vault_file="$PWD/deployment/group_vars/production.yml"
startup secrets update -r "$vault_file" --field-set api_key - --create-in "$vault_file" --dry-run
```

Review the preview, then repeat without `--dry-run` to apply it. `--create-in`
adds a field without an existing Vault block; otherwise a missing field is an
error. Use an absolute path because a relative `--create-in` is resolved against
the directory selected by `-r`. Repeat `--field-set <name> -` to be prompted for
several fields in one run; piped stdin feeds only one field per invocation.

To set or add a single field in one file, `update-inline-field` prompts the same
way; `--create` appends the field when the file has no Vault block for it:

```bash
startup secrets update-inline-field -f deployment/group_vars/production.yml \
  --field api_key --create
```

`get-field` prints a decrypted value. Advanced operations such as
`rotate-password` require care: encryption-password rotation does not update
the password backend or the GitHub Actions secret automatically. Inspect the relevant
`startup secrets <command> --help` before proceeding. Prefer a hidden prompt or stdin
over a value in the arguments, such as `--field-set <name> <value>`.

## Shared deployment releases

Projects call the public [`Deploy-your-Startup/deploy`](https://github.com/Deploy-your-Startup/deploy)
directly and pin one of its releases: immutable `vX.Y.Z` tags whose shared
workflows and actions refer to that same tag, so a later change there does not
change what a project on an earlier release runs.

### Update one project

```bash
startup update --check
startup update
```

Run it in the project. The only active deployment version is the external
`uses:` reference in `.github/workflows/startup.yml`. Build, deploy and
infrastructure workflows call that local entry, and local CLI operations read
the same reference. `startup update` selects a released commit and migrates
supported older callers, removing `deployment/shared-roles.ref` and
`deployment/shared-roles.sha256`. Before removing them it verifies the actual
CLI locked by the deployment: updating a global CLI alone does not update that
project runtime. Upgrade its CLI dependency and `uv.lock` first when requested. Review the diff, commit and push to adopt it;
the command itself deploys nothing and changes no other project.

`startup update --version <release>` selects a specific release or full commit,
including an earlier version. Rolling back to a pre-router release restores
its legacy direct callers and role pin files. Unknown custom shared workflows
are refused before files change, so their migration can be reviewed explicitly.

Cloudflare Pages uses the same entry and commands without an Ansible directory.
From another directory, use `startup update --project-dir <project>`.

`startup update --version latest` changes the one reference to `main`. Plain
updates then preserve that explicit choice. Every merge to the shared source
can affect such a project, so keep deployed applications pinned to a release.

Local Ansible commands materialize `deployment/.shared-roles` at the configured
version and refuse modified checkouts. CI exports without Git metadata are
compared with an independently fetched tree of the same commit. There is no
second checksum to maintain. Never edit `.shared-roles` directly.

The reference configures the next operation; it does not prove what last
succeeded on a server. Use the successful GitHub Actions deployment run as the
execution record. Copier answers record the original template render only.
`startup ansible pin` remains the underlying update command, but `--roles-only`
cannot split local roles from CI for a single-version project.

### Use a fork

To run your own changes, fork `Deploy-your-Startup/deploy`, publish releases in
the fork with its `mise run release vX.Y.Z`, and move the project once:

```bash
startup migrate deploy --source <owner>/<fork> --dry-run
startup migrate deploy --source <owner>/<fork>
```

The fork is recorded in `deployment/shared-roles.source`; `startup update` then
follows its releases. `startup migrate deploy` without `--source` moves the
project back.

### Move a project from an owner copy

Projects created before `Deploy-your-Startup/deploy` call a per-owner
`<github-owner>/deploy-your-startup` copy that `startup sync` maintains, as do
projects bootstrapped from template versions without `deploy_repository`. Move
each project once:

```bash
startup migrate deploy --dry-run
startup migrate deploy
```

It points the shared workflow references at `Deploy-your-Startup/deploy`, pins
its current release and refreshes the role pin; it does not reproduce the old
pin. Jobs that call `build-and-deploy-service.yml` also get the permissions its
nested jobs request (`id-token: write` among them): GitHub does not extend them
to another owner's reusable workflow, so such a build would not start. Running
it again on an already moved project adds only that grant. Review, commit and push. Until then `startup update --version <release>`
still works against the owner copy, and `startup sync` keeps that copy current.
Once no project calls the copy, archive it instead of deleting it, so old pins
stay available for a rollback. Organizations that restrict GitHub Actions must
allow `Deploy-your-Startup/deploy`.

## Update an application template

Copier records your project's template source, baseline and public settings in
`.copier-answers.yml`. Keep that file committed. From a clean project checkout,
preview and apply the same tested target tag or commit:

```bash
startup template update --version <template-tag-or-commit> --dry-run
startup template update --version <template-tag-or-commit>
```

The preview runs an update in a temporary Git clone and shows tracked diffs and
new file names. Resolve conflicts and run affected project checks before
committing the updated files and Copier answers. Existing
`deployment/group_vars` files are preserved. Updates do not commit, push,
deploy or decrypt Vault. Commit local template changes before using `HEAD` so
Copier records a reachable baseline for later updates. The default target is the
template's HEAD; pass a tag or commit for repeatable updates.

Templates declaring `deployment_version: single` require migration with
`startup update` before an application update. The CLI refuses an incompatible
order before writing application files, and preserves the selected deployment
version rather than silently upgrading it.

The update renders `deploy_repository` and `deploy_ref` from the project's
current shared deployment (`.github/workflows/startup.yml`, with legacy pin
fallback for older projects), not from the original answers, and keeps the project's line where
a workflow conflict only differs in the release comment after that reference.

Copier keeps earlier divergences as customizations, so both modes also compare
the agent harness files the template owns (template ADRs 0001-0099, testing
policy, commit conventions and their link check) with a fresh render at the
target version. A warning lists files that differ, are missing, or use a
template ADR number without coming from the template. Templates can declare
their own list under `harness` in `startup-template.yml`. The warning does not
change files or the exit status; align the files or record why they diverge.

For a project without Copier answers, record its original baseline first:

```bash
startup template adopt --version <baseline-tag-or-commit>
```

Review and commit the answers. Adoption records existing customizations; it does
not apply historical template changes. Shared deployment updates remain a
separate `startup update` operation.

## Optional application login

Templates declaring `authentication: oidc` in `startup-template.yml` expose
Auth0, Keycloak (existing realm), another OIDC provider, and no login. The
template routes `/oauth2/callback` on its base domain to OAuth2 Proxy and keeps
protected routes behind that proxy.

For Keycloak or another OIDC provider, register a confidential Authorization
Code client with `https://<base-domain>/oauth2/callback` and enable PKCE S256.
Use the exact HTTPS issuer published in discovery, including any trailing slash.
Bootstrap prompts for the client credentials and stores them in the project
vault. For unattended bootstrap, use `--oidc-issuer`, `--oidc-client-id` and
`--oidc-client-secret-stdin`. This configures browser login. For API clients,
configure the bearer issuer and audience explicitly in the project.

Select Auth0 in the wizard or pass `--auth0-tenant <tenant>`. Install the official Auth0 CLI;
in a terminal without a usable login, the CLI starts `auth0 login` for you.
Unattended runs need that login beforehand. For non-interactive bootstrap with
such a template, supply a login configuration or explicitly choose `--without-auth`.

For an existing project, use `startup auth0 setup --help`. After deployment,
`startup auth0 validate --tenant <tenant> --base-domain <domain>` opens a temporary
browser for a real login and checks the protected API and secure HttpOnly
session without saving authentication state.

## Optional Sentry error tracking

Full-stack bootstrap asks whether to set up Sentry. It needs a personal token
with `org:read`, `team:read`, `project:read` and `project:write`; organization
tokens, which `sentry-cli login` creates, only carry `org:ci`. In a terminal
without a usable token, the CLI opens Sentry's personal token page
(`/settings/account/api/auth-tokens/`), reads the pasted token hidden, checks
its scopes and saves it in `~/.sentryclirc` like `sentry-cli` does. Set
`SENTRY_URL=https://de.sentry.io` for an EU organization. `sentry-cli` itself
is not required. Unattended runs need the token beforehand, in
`~/.sentryclirc` or `SENTRY_AUTH_TOKEN`. Bootstrap then creates a Django project named after the
startup, or reuses it, and saves its DSN as `backend_sentry_dsn` in the
project vault. Non-interactive bootstrap skips Sentry unless you pass
`--sentry-org <org>`; `--sentry-dsn` still accepts an existing DSN.

For an existing project, run `startup sentry check` and then
`startup sentry setup --project-name <name>` in its repository, and deploy.
The organization defaults to `[defaults] org` in `~/.sentryclirc`.

## Contributing

Clone this repository and install the locked development dependencies. Use
global uv, mise and the Python version committed in `.python-version`:

```bash
git clone https://github.com/Deploy-your-Startup/cli.git
cd cli
uv sync --locked --extra dev
uv run startup --help
mise run lint
mise run test
```

`mise run format` applies formatting and fixes; `mise run lint` only checks
formatting, lint and types. Both use the project-pinned tools through uv. The
underlying `make.sh` exposes the same commands.

To install your checkout as a global tool, run
`uv tool install --reinstall deploy-your-startup-cli --from .` from this repository.
For focused tests, see [tests/README.md](tests/README.md). Read
[AGENTS.md](AGENTS.md) for contributor conventions and product direction.
Maintainers publish releases as described in [CLI releases](docs/releases.md).

## Support and license

Report reproducible problems in [GitHub Issues](https://github.com/Deploy-your-Startup/cli/issues).
Include your OS, command and redacted error output. Keep passwords, tokens and
decrypted configuration out of reports.

MIT (as declared in `pyproject.toml`).

For an encrypted whole-file secret, pipe its contents to
`startup secrets update -r deployment --file-stdin <filename> --dry-run`,
then repeat without `--dry-run`. Exact UTF-8 contents are preserved.

Saved Hetzner tokens are reused only for their recorded project. For isolated
automation, set `HETZNER_BOOTSTRAP_TOKEN_FILE` to a dedicated absolute path.
An explicitly supplied token takes precedence over saved credentials.

### Templates with shared KPI tracking

Templates declaring `kpis: true` in `startup-template.yml` request shared
`oauth2-proxy` and `kpis` roles before project setup. Bootstrap syncs an older
owner deployment copy when those roles are missing, records its immutable role
revision and checksum, creates a stable public website UUID, and encrypts three
independent credentials: `kpis_db_password`, `kpis_app_secret` and
`kpis_admin_password`. Resuming a configured project preserves the UUID and
credentials. Templates without this capability retain their existing behavior.

Read the admin password with `startup secrets get-field -f deployment/group_vars/production.yml --field kpis_admin_password`. Use the
project's `kpis_enabled` setting to stop frontend tracking, without deleting
stored analytics. Auth0 setup supports the shared `oauth2_proxy_enabled` toggle
and retains `oauth_enabled` for older templates with a local proxy role.

## Service lint contract

Every service exposes `./make.sh format`, which writes fixes, and
`./make.sh lint`, which only checks; CI calls only `lint`. Run
`startup lint-contract --project-dir ./my-startup` to check the committed files
without running any tools or changing anything. It fails when:

- a `make.sh` lacks `set -e`, or implements `lint` without `format` (or the reverse);
- a script or mise task calls `uvx` instead of tools pinned in `pyproject.toml`;
- a Python service has no `.python-version`, ty is not pinned exactly
  (`ty==<version>`), or a Django service lacks `django-stubs`;
- `mise.toml` manages `uv` or `python`, or the project ships Git hooks such as
  `.pre-commit-config.yaml`;
- a workflow calling `build-and-deploy-service` has no `pull_request` trigger,
  or a deployed service with `lint` is not gated by `run_lint: true`.

A pass confirms the contract's structure, not that `./make.sh lint` succeeds;
run that, or let CI run it, for the actual checks.

## Public legal information and consent

Use `startup doctor --project-dir ./my-startup` to check the generated public
policy configuration without contacting accounts or checking machine prerequisites.
It fails on missing operator details, pending review and invalid analytics settings;
it does not certify legal compliance or live behaviour.

New compatible templates contain `site-policy.json` under `frontend/src/data/`
(Vue) or `backend/project/` (Django). Complete the operator name, postal address,
contact email and project-specific privacy notice; set `reviewed: true` only
after review. `additionalImprint` holds applicable registration/representation
information. `analytics` accepts `off` or `consent`, and `revision` is a positive
integer increased when consent purposes change. Django currently supports `off`
only. These are public values; never place secrets in this file.

Bootstrap accepts `--site-policy /absolute/path/to/operator.json` to install an
already reviewed configuration in a compatible template before the first commit.
It preserves a matching configuration on resume and rejects conflicting operator
data. Without this option the generated pages remain explicit drafts and optional
analytics stays off. Older template releases do not support this option; select a
reviewed compatible revision explicitly until a compatible release is published.

Vue uses locally bundled CookieConsent (`vanilla-cookieconsent`, MIT), with no
account or hosted consent service. Analytics needs both valid runtime Umami
configuration and a reviewed policy with `analytics: consent`. Accept, reject and
withdraw are available; withdrawing reloads the page to discard tracker listeners.
Shared-role sync alone cannot add these application pages or consent controls.


### Your startup Factory

The guided installer creates a local Factory before your first startup. Its
versioned workspace includes an empty startup registry, public contribution
repositories and optional Factory Hub integration. CLI-only installation remains
available without onboarding.

```bash
startup factory onboard
```

Choose a workspace folder (default `~/Projects/startup-factory`). When another
folder already uses that name, onboarding suggests the next free one, such as
`~/Projects/startup-factory-2`, and asks again instead of stopping. For an empty
folder, onboarding checks for a same-named private repository under the connected
GitHub account and offers to reuse its history and startup registry. Setup checks
required tools before creating Factory files, installs missing workspace tools
using Homebrew when available, installs the declared
mise runtimes and clones public tooling. Without Homebrew it prints the missing
prerequisites; install them and rerun with the same folder. Existing Factory files
and applications are preserved. Cloud setup starts only after bootstrap's plan
and approval. Optional discovery runs in Factory Hub and needs separate engine credentials.

For an existing Factory, pause old discovery schedules, save a private backup
including ignored files and review the [migration guide](https://github.com/Deploy-your-Startup/startup-factory-hub/blob/v2026.12.13.8/docs/sprowi.md).
From the clean portfolio directory run `startup factory onboard --project-dir . --upgrade-hub`
first. It imports the local history without starting a discovery run. Then preview
`startup template update --version v0.1.43 --dry-run` and apply it without
`--dry-run`. Finish with the guide's finalization step. Back up
`.factory-hub/` privately on each machine. Only enable one schedule.

The Factory becomes its own Git repository with a first commit of its files.
Onboarding then offers to back it up to a private GitHub repository named after
the folder, under the connected account. Declining or a GitHub error keeps the
Factory local and prints the command to retry. An existing repository of that
name is never changed. Startups registered later are committed to the Factory,
and pushed when it has a GitHub remote. Startup repositories stay separate:
`projects/` is ignored by the Factory's Git history.

For a Factory created earlier without Git or GitHub, run:

```bash
startup factory init --github --project-dir ~/Projects/startup-factory
```

It asks before committing an existing folder's files and before creating the
repository.

To create only the workspace:

```bash
startup factory init --project-dir my-factory --version v0.1.23 --setup
cd my-factory
startup bootstrap
```

Factory creation and setup save progress locally, outside the generated repository.
After an error or interruption, recover the saved folder and continue:

```bash
startup factory status
startup factory init --resume
# To continue into the first-startup wizard:
startup factory onboard --resume
```

These commands select the latest saved Factory. Add `--project-dir <folder>` to
select another one. Status shows the absolute folder, template, last completed
step, failed step and actual generated-file state. Resume restores the saved
options, preserves owner files and rechecks tools and setup commands rather than
trusting saved completion flags. Rendering uses a local snapshot; interrupted
publication adds missing files and stops on conflicting owner edits.

Progress lives under the local Startup configuration directory
(`~/Library/Application Support/startup/workspaces` on macOS,
`~/.config/startup/workspaces` on Linux). It stores public inputs and failure types,
without credentials or raw error logs. This records local Factory setup; startup
bootstrap and live deployment remain separate operations.

The CLI pins the Factory template by commit. `--template` and `--version` select a reviewed
alternative; new/empty destinations and matching existing Factories are accepted.
A retry never applies template updates. `startup template update` needs the
committed Factory, including `.copier-answers.yml`.


Outside a Factory, bootstrap also finds completed saved workspaces and Factories
immediately under `~/Projects`, including older workspaces without a marker.
A single match becomes the suggested parent folder; multiple matches offer a
choice. With `--yes`, multiple matches require an explicit `--output-dir` or
running inside the intended Factory. An explicit output folder always wins.
Factory onboarding and bootstrap folder prompts support Tab completion, including
home-directory shorthand (`~`) and spaces. The project path is shown before setup.

Inside a Factory, bootstrap defaults to `projects/startups`. It registers the
actual Git remote in `projects.yaml` even if a later step fails. Existing entries
and comments survive, and conflicting repository mappings stop setup. Only name
and repository are recorded; verify Actions, DNS, HTTPS and cluster access before
adding live deployment metadata. For an already cloned startup, use
`startup factory register projects/startups/example-app`.

### Vue + NestJS

Choose **Vue + NestJS** in `startup bootstrap` for a TypeScript application with
plain Vue, PostgreSQL and one NestJS image serving both the API and frontend.
Unattended runs select
`--template https://github.com/Deploy-your-Startup/vue-nestjs-template.git`. The
CLI pins a tested immutable template revision; `--template-version` overrides it.
Local-only setup uses Copier as described in the template README; bootstrap
provisions and deploys. Shared roles, Vault and namespace configuration follow
the other full-stack templates. Public launch still requires reviewed access
control, operator/privacy details, backups and verification.

### Local Startup Factory Hub

Start Docker with Compose and run `startup factory onboard`. On a fresh
installation Docker downloads the public [Windmill OSS image](https://github.com/Deploy-your-Startup/startup-factory-hub/blob/main/WINDMILL-SOURCE.md)
for your processor. It builds the worker environment locally. Once the
[Hub](http://127.0.0.1:8787) opens, choose a model provider.

To enable a review slot for trusted projects, run
`FACTORY_PREVIEW_PORT=18993 startup factory onboard --project-dir . --hub-only`.
Choose a free loopback port per portfolio. The CLI remembers the port and starts
the separate preview service from the installed worker image on subsequent
onboarding runs. A terminal release action configured in the project can use
this slot until product review or expiry. Use only synthetic data.

Additional portfolios get separate Docker Compose projects, loopback ports,
workers and storage. Use the URL printed by the CLI. Reopen an existing
portfolio with `startup factory onboard --project-dir . --hub-only`.

New empty portfolios mount `projects/startups` read-only on the local workers.
Keep private files outside that directory. The Hub can work with committed
code without keeping your GitHub login. This mode does not publish pull requests
automatically. To connect through GitHub instead, supply a repository-scoped
`FACTORY_GITHUB_TOKEN` from your secret manager during the initial setup and
registration. Select the startup repositories and grant **Contents** and
**Pull requests** read and write access for automatic pull requests. Grant
**Actions** read-only access to check CI runs. For an existing token, edit
its permissions in GitHub. Existing connections keep their mode.

For an agent, supply an owned domain, a directory and an approved monthly
gross limit in the project currency. This example authorizes billed resources
up to that estimate. Login and Keychain authorization may still be required.

```bash
startup factory onboard --project-dir ~/Projects/my-factory \
  --base-domain hello.example.com --max-monthly-cost 25 --yes
```

Set `--project-name` and `--github-username` to override the defaults.
The standard Factory deployment checks the active GitHub.com login before
provisioning. It uses HTTPS with GitHub CLI credentials for workflow pushes.
If workflow access is missing, a trusted GitHub SSH connection authenticated
as that same account also works. Interactive setup can request missing
permissions in the browser. With `--yes` or an environment token it stops
before provisioning if neither route is available.

Use `--hetzner-token-stdin` for an existing empty project. Add
`--konsoleh-dns` to create a missing A record for a single subdomain in
KonsoleH. This needs a browser login and leaves existing hosts and nameservers
alone. Otherwise follow the DNS instructions if your provider requires them.
Repeat the same command after an interruption. A matching pushed project goes
straight to registration and verification.

In the Hub, choose **Gelände** to see all factories on one floor. Zoom with
the mouse wheel or a pinch gesture, drag to move around, and press **0** to
fit all factories. **Zum Board** returns to your custom arrangement.

To upgrade from either of the two previous CLI releases, finish active jobs,
update the CLI and run
`startup factory onboard --upgrade-hub` from your existing Factory folder.
Select the same folder. The CLI checks the repository and revision, preserves
local changes by stopping if the checkout is dirty, and restarts the Hub
using its existing data directory and database volume. Other revisions
require manual review.

Application templates include `factory-interface.yaml` or `startup-interface.yaml` for the commands
and documents a startup provides and `factory.yaml` for station settings.
Each startup owns its workflow. Existing portfolios may retain a root
`factory.yaml`. For existing projects, [declare the test commands](https://github.com/Deploy-your-Startup/startup-factory-template/blob/main/template/docs/factory.md)
before the first run.

In the Factory designer, open **Linie bearbeiten** to preview a split build or
add a second reviewer. Save to apply the line to future orders in that Factory.
Orders already running retain their original settings. The owner approves
the plan before implementation. Checks and at least one review are required
before handoff.

From the portfolio folder, register a startup already cloned under `projects/startups`:

```bash
startup factory register projects/startups/my-startup
```

With a connected Hub this saves the registry entry and verifies the repository connection. Retry the same command after correcting an access or connection error. A repeat keeps the existing project and Factory IDs. Guided bootstrap uses the same registration after creating a repository.

GitHub authorizes repository access per owner. The setup opens the fine-grained token form and accepts the token through a hidden terminal prompt. The application stores it as a Windmill secret. The model dialog offers Claude via Anthropic, OpenAI, OpenRouter, Ollama, custom compatible endpoints, and ChatGPT via Codex. You can keep an existing connection.

## SSH security

Run `startup doctor --ssh-context <context>` to verify a fresh managed SSH login. Review [key exchange, host trust and migration](docs/ssh-security.md) before upgrading older endpoints.

### Planning file storage

Run `startup factory onboard --project-dir . --hub-only` for the interactive
storage choice. Use `--artifact-storage local` to keep drafts and approved
files on the shared local volume. Use `--artifact-storage github` to create
or verify the signed-in owner's private `factory-artifacts` repository and
archive files there after approval. Keep the token scoped to the intended
repositories. Select the artifact repository with Contents write access when
authorizing the Factory token. An existing token with access is reused.
The CLI checks repository identity and permissions again on resume. It will
stop if the account, visibility or saved target changes. Installing or updating
the CLI alone creates no artifact repository.
