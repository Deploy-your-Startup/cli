# Private Factory Hub pilot

Use one dedicated x86-64 Linux VM with a single ready k3s node, local-path
storage, Kubernetes Secret encryption, Python 3 and OpenSSL. Provision it with
the private deployment workflow (`network_mode: private`) and verify the host
key before using root SSH. Allow the operator's device in Tailscale. Check the
cloud firewall separately, including IPv6. Keep public SSH, HTTP, HTTPS and
the Kubernetes API closed. The installer does not order servers, change
firewalls, configure DNS, or require a local Kubernetes context.

On the operator's computer, install Tailscale, OpenSSH, Git, GitHub CLI,
gzip and Docker Buildx with linux/amd64 support. Sign in to GitHub locally
with read access to the Hub repository. A 4 GB VM ran a sequential pilot.
Choose a larger node before increasing worker concurrency.

```sh
startup factory remote install --host factory-test --dry-run
startup factory remote install --host factory-test
startup factory remote status --host factory-test --browser
startup factory remote open --host factory-test
```

Replace `factory-test` with the short Tailscale DNS name. The dry run checks
SSH and cluster prerequisites without writing resources. Confirm the install
when prompted. Use `--yes` for a preauthorized install. The CLI builds the
pinned Hub and Windmill OSS locally, streams images into k3s over SSH and
starts PostgreSQL, Windmill, control and work consumers and the UI in
`factory-hub`. Only ClusterIP services are created. No registry push is needed.
The CLI checks an unauthenticated request is rejected and loads the board with
the UI credential. Status therefore creates a Windmill state job.

On a Hub with the optional offline runner pilot, status and open also accept
the dedicated factory-runners namespace when it has both the
`startup.dev/runner-pilot=true` marker and restricted Pod Security enforcement.
The Hub namespace must still match the pinned base installation. Status checks
the Hub, not runner isolation. Install refuses this extended layout, including
a repeat install. Use the private deployment workflow for the extension.

Keep the terminal open while using the browser. Closing the tab ends the
loopback tunnel. The services continue on the VM. Retry the same install after
an interruption. A matching completed installation is verified in place. The
command refuses foreign namespaces and other Hub revisions. Upgrades,
migration of local data, Docker builds in stations, automatic per-station
Kubernetes Jobs and production recovery are outside this pilot.

## Credentials and trust boundaries

**Use synthetic projects and fake provider keys only.** A synthetic API key
submitted to connect a provider was readable in the Windmill job arguments
with a UI credential. The stored Windmill variable was marked secret. That
did not remove the earlier job input. Treat job history as readable by Hub
operators. Never paste an actual credential into this pilot.

* Provisioning stays with the operator. Keep Hetzner, Tailscale OAuth and the
  encrypted deployment files in the infrastructure project. Keep its Vault
  password in Keychain or the configured password backend. Do not mount that
  directory, the SSH agent, a kubeconfig or a personal GitHub login in a pod.
* The installer uses a fresh Git checkout. It sends built images and bootstrap
  instructions. The VM creates its own database password and Hub credentials.
  The server has a private admin volume and a root-only seed password file.
  Workers have database access and share project storage. The UI key travels
  to a temporary browser over SSH and is never placed in the URL.
* Treat the VM as a single trust domain. A NetworkPolicy can take effect after
  a new pod has already started. This setup cannot isolate untrusted projects.
  A blocked-network probe under a separate seccomp profile is insufficient
  evidence for the actual Windmill worker.

## Before enabling real repositories

1. Introduce a private credential intake outside Windmill job arguments.
   Store encrypted values through the trusted control service. Send opaque
   references in job inputs. Resolve access against the registered project,
   approved station and exact revision. Test disclosure through the scoped UI
   token, job input, result, retries, logs, artifacts and subsequent jobs.
2. Install a GitHub App on explicitly selected repositories. Keep the signing
   key with a trusted issuer. Mint a short-lived installation token scoped to
   one repository and read-only contents for checkout. Give a separate approved
   publisher only the permissions needed to push a branch and open a PR.
   Transfer source snapshots and reviewed diffs across the runner boundary.
   Keep publishing credentials out of build and model processes.
3. Keep deployment Vault access in a separate trusted deployment step. Resolve
   only approved fields in memory at execution time. Give isolated project
   jobs neither the Vault password nor a decrypted environment. Check
   network restrictions from process startup, including node and metadata
   access, and remove shared storage and database access from project code.

See [GitHub installation tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app),
[Ansible Vault](https://docs.ansible.com/ansible/latest/vault_guide/vault.html)
and [Windmill variables](https://www.windmill.dev/docs/core_concepts/variables_and_secrets).
