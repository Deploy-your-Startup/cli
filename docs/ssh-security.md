# Secure SSH access

Run `startup doctor --ssh-context shop` with the name of a managed Kubernetes
context. This opens a fresh SSH connection, checks the known host and runs
`true`. Only algorithm names are shown. It does not retrieve Kubernetes
credentials or inspect an existing tunnel. A missing context, failed login or
unverified hybrid exchange returns a nonzero status. An unknown signature
label means that OpenSSH did not report a recognized diagnostic.

New SSH connections for managed Kubernetes tunnels, kubeconfig transfers,
BYOS key installation and standard Ansible deployments require a hybrid key
exchange. The SSH client must support ML-KEM or SNTRUP with X25519. Update both
ends first. Set `STARTUP_SSH_PQ=mlkem-only` for ML-KEM exclusively.
`STARTUP_SSH_PQ=preferred` uses OpenSSH defaults and can fall back to classical
exchange. Existing multiplexed sessions retain their original negotiation.
Direct Kubernetes API connections and Git transports are independent.

An existing managed tunnel requires a known host key. First-time BYOS and
kubeconfig setup can accept new hosts. Verify host keys independently before
connecting. For Ansible, add verified OpenSSH entries to
`deployment/ssh_known_hosts` and use `STARTUP_SSH_REQUIRE_PINS=true` to require
that file. Never publish private connection details. Configure CI separately
using the shared deployment action's SSH policy.

## Choose a signing key

New CI keys default to RSA-4096 for compatibility. Use RSA with SHA-2.
RSA and Ed25519 are classical signatures. A hybrid exchange protects session
confidentiality but does not upgrade these signatures. Existing keys stay in
place. Use a separate passphrase-protected personal key on each device.
Select it explicitly with `--ssh-public-key` when several identities exist.

Where the client, agent, provider key intake, runner and server support
`ssh-mldsa44-ed25519`, use `ssh-keygen -t mldsa44-ed25519` with OpenSSH 10.6
or later. For a compatible new project set
`STARTUP_CI_KEY_TYPE=mldsa44-ed25519` before bootstrap. Check every participant
first. Generation fails on incompatible clients. Never assume a provider
supports a key solely because the local client does.

## Migrate without losing access

1. Retain the current session and verify an independent recovery route.
2. Add the new public key alongside the old one through a trusted channel.
3. Run
   `startup doctor --ssh-context shop --identity-file ~/.ssh/new_key` to test
   the replacement without editing the saved context. This direct check ignores
   SSH configuration files to prevent fallback to other configured identities.
   Load an encrypted key in your agent first. Check the
   signature and hybrid exchange. Verify Kubernetes access and any CI deploys
   that use the new key.
4. Remove the old authorization only after explicit approval and a successful
   independent test. Verify continued access. Treat host keys, CI credentials
   and personal keys as separate rotations.
