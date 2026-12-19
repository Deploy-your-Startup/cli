"""``startup ssh``: inspect and harden SSH access without locking anyone out.

Every change is provisional. The node itself restores its previous policy after
a few minutes unless fresh logins with the operator's access and the deploy key
succeeded, so losing the connection halfway cannot leave it unreachable.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import click

from cli import ansible_commands as ansible
from cli.cluster_commands import require_cluster_owner
from cli.playbook_inputs import normalize_inventory_value

# Hybrid post-quantum key exchanges in order of preference. A node offers the
# ones its OpenSSH supports: Ubuntu 24.04 has sntrup761, 26.04 also ML-KEM.
HYBRID_KEX = (
    "mlkem768x25519-sha256",
    "sntrup761x25519-sha512",
    "sntrup761x25519-sha512@openssh.com",
)
# Login keys that combine ML-DSA with Ed25519, available since OpenSSH 10.6.
HYBRID_TYPE = "ssh-mldsa44-ed25519"
POLICY = "/etc/ssh/sshd_config.d/00-startup-ssh.conf"
STATE = "/run/startup-ssh"
UNIT = "startup-ssh-rollback"

# OpenSSH 10.6 prints setting names in mixed case, earlier releases in lower case.
# A server does not need the SSH client, so only sshd itself is asked.
INSPECT = f"""set -eu
/usr/sbin/sshd -t
/usr/sbin/sshd -T | grep -iE '^(passwordauthentication|kbdinteractiveauthentication|pubkeyauthentication|pubkeyacceptedalgorithms|kexalgorithms) '
echo "version $(/usr/sbin/sshd -V 2>&1 | grep -o 'OpenSSH_[^,]*' | head -n1)"
for name in {" ".join(HYBRID_KEX)}; do
    if /usr/sbin/sshd -t -o "KexAlgorithms=$name" 2>/dev/null; then supported="${{supported:-}}$name,"; fi
done
echo "supported ${{supported:-none}}"
echo "package $(apt-cache policy openssh-server 2>/dev/null | awk '/Candidate:/ {{print $2}}')"
echo "service $(systemctl is-active ssh.service || true)"
echo "pending $(systemctl is-active {UNIT}.timer {UNIT}.service | grep -cE '^(active|activating)$' || true)"
echo "policy $(if [ -f {POLICY} ]; then sha256sum < {POLICY} | cut -d' ' -f1; else echo none; fi)"
"""

# Restores the policy that was active before the pending change.
POLICY_ROLLBACK = f"""set -eu
if [ -f {STATE}/previous ]; then
    install -m 0644 {STATE}/previous {POLICY}
else
    rm -f {POLICY}
fi
/usr/sbin/sshd -t
systemctl reload ssh.service
"""

# The rollback is scheduled before the first change. Every later failure, even a
# lost connection or a killed shell, therefore ends in the previous state.
ARM = f"""set -eu
if systemctl is-active --quiet {UNIT}.timer; then echo 'Another change is pending.' >&2; exit 1; fi
rm -rf {STATE}
mkdir -m 0700 {STATE}
cat > {STATE}/rollback <<'ROLLBACK'
@ROLLBACK@ROLLBACK
@STAGE@
systemd-run --quiet --unit={UNIT} --on-active=@SECONDS@ --timer-property=AccuracySec=1s /bin/sh {STATE}/rollback
restore() {{ echo "$1" >&2; /bin/sh {STATE}/rollback; systemctl stop {UNIT}.timer; exit 1; }}
"""

CONFIRM = f"""set -eu
systemctl stop {UNIT}.timer
if systemctl is-active --quiet {UNIT}.service; then exit 1; fi
@CHECK@
rm -rf {STATE}
"""

RESTORE = f"""set -eu
/bin/sh {STATE}/rollback
systemctl stop {UNIT}.timer || true
"""


@dataclass(frozen=True)
class Node:
    name: str
    host: str
    user: str
    port: str
    deploy_key: str
    # Bring-your-own-server projects reach their nodes with the deploy key only.
    operator_uses_deploy_key: bool

    def command(self, *options: str, deploy_key: bool = False) -> list[str]:
        """An SSH command that always opens a connection of its own."""
        identity: list[str] = []
        if deploy_key:
            # Without the operator's configuration and agent, only the deploy
            # key itself can satisfy this login.
            identity = ["-F", "/dev/null", "-oIdentityAgent=none"]
        if deploy_key or self.operator_uses_deploy_key:
            identity += ["-oIdentitiesOnly=yes", "-i", self.deploy_key]
        return [
            "ssh",
            *identity,
            "-oBatchMode=yes",
            "-oConnectTimeout=10",
            "-oControlMaster=no",
            "-oControlPath=none",
            "-oStrictHostKeyChecking=accept-new",
            *options,
            "-p",
            self.port,
            f"{self.user}@{self.host}",
        ]

    def run(self, script: str) -> subprocess.CompletedProcess[str]:
        shell = "sh -s" if self.user == "root" else "sudo -n sh -s"
        return _ssh([*self.command(), shell], script)


@dataclass(frozen=True)
class State:
    version: str
    package: str
    hybrid_login: bool
    passwords: bool
    public_keys: bool
    offered: tuple[str, ...]
    hybrid: tuple[str, ...]
    service: str
    pending: bool
    policy: str

    @property
    def classical(self) -> bool:
        return bool(set(self.offered) - set(HYBRID_KEX))


def _ssh(command: list[str], script: str = "") -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            input=script,
            text=True,
            capture_output=True,
            timeout=45,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 255, "", "SSH timed out.")
    except OSError as exc:
        raise click.ClickException(
            "OpenSSH is not installed on this computer."
        ) from exc


def _client_kex() -> set[str]:
    return set(_ssh(["ssh", "-Q", "kex"]).stdout.split())


def _inspect(node: Node) -> State:
    result = node.run(INSPECT)
    if result.returncode:
        raise click.ClickException(
            f"{node.name}: cannot read the SSH configuration.\n{result.stderr.strip()}"
        )
    values = {
        name.lower(): value
        for name, _, value in (
            line.partition(" ") for line in result.stdout.splitlines()
        )
    }
    supported = values["supported"].split(",")
    return State(
        version=values["version"],
        package=values["package"],
        hybrid_login=HYBRID_TYPE in values["pubkeyacceptedalgorithms"].split(","),
        passwords=values["passwordauthentication"] != "no"
        or values["kbdinteractiveauthentication"] != "no",
        public_keys=values["pubkeyauthentication"] == "yes",
        offered=tuple(values["kexalgorithms"].split(",")),
        hybrid=tuple(name for name in HYBRID_KEX if name in supported),
        service=values["service"],
        pending=values["pending"] != "0",
        policy=values["policy"],
    )


def _login_problem(node: Node, hybrid: tuple[str, ...]) -> str | None:
    """Log in anew as the operator and as CI, allowing only hybrid key exchanges."""
    usable = [name for name in hybrid if name in _client_kex()]
    if not usable:
        return (
            "The node and this computer share no hybrid key exchange. Update OpenSSH."
        )
    option = f"-oKexAlgorithms={','.join(usable)}"
    for label, deploy_key in (("Operator", False), ("Deploy key", True)):
        for attempt in range(3):
            result = _ssh([*node.command(option, deploy_key=deploy_key), "true"])
            if result.returncode == 0:
                break
            if attempt < 2:
                time.sleep(1)
        else:
            return f"{label} login failed: {result.stderr.strip()}"
    return None


def _hybrid_login(state: State) -> str:
    """Whether the server and this computer are ready for hybrid login keys."""
    if not state.hybrid_login:
        offered = re.search(r"(\d+)\.(\d+)p", state.package)
        if offered and (int(offered[1]), int(offered[2])) >= (10, 6):
            return f"update the server first, {state.package} is available"
        return (
            "not possible yet, the server needs OpenSSH 10.6 "
            f"(its distribution offers {state.package or 'no known version'})"
        )
    if HYBRID_TYPE not in _ssh(["ssh", "-Q", "key"]).stdout.split():
        return "server ready, this computer needs OpenSSH 10.6"
    return "server and this computer ready, check the CI runner"


def _report(node: Node, state: State, problem: str | None) -> None:
    def on(value: bool) -> str:
        return "on" if value else "off"

    click.echo(f"\n{node.name} ({state.version})")
    click.echo(f"  Password login:          {on(state.passwords)}")
    click.echo(f"  Classical key exchange:  {on(state.classical)}")
    click.echo(f"  Hybrid key exchange:     {', '.join(state.hybrid) or 'unsupported'}")
    click.echo(f"  Hybrid login keys:       {_hybrid_login(state)}")
    click.echo(f"  Operator and deploy key: {problem or 'both log in'}")
    click.echo(
        f"  Startup policy:          {'none' if state.policy == 'none' else 'installed'}"
    )
    if state.pending:
        click.echo("  Unfinished change:       the node is about to roll back")


def _policy(state: State) -> str:
    return (
        "# Managed by `startup ssh harden`; `startup ssh harden --revert` removes it.\n"
        "PasswordAuthentication no\n"
        "KbdInteractiveAuthentication no\n"
        f"KexAlgorithms {','.join(state.hybrid)}\n"
    )


def _differs(state: State, revert: bool) -> bool:
    if revert:
        return state.policy != "none"
    wanted = hashlib.sha256(_policy(state).encode()).hexdigest()
    return state.policy != wanted or state.passwords or state.classical


def _arm(rollback: str, stage: str, seconds: int) -> str:
    """Shell code that schedules the rollback and then allows a change."""
    return (
        ARM.replace("@ROLLBACK@", rollback)
        .replace("@STAGE@", stage)
        .replace("@SECONDS@", str(seconds))
    )


def _policy_script(policy: str | None, seconds: int) -> str:
    stage = f"if [ -f {POLICY} ]; then cp {POLICY} {STATE}/previous; fi"
    install, verify = f"rm -f {POLICY}", ""
    if policy is not None:
        stage += f"\ncat > {STATE}/policy <<'POLICY'\n{policy}POLICY"
        install = f"install -m 0644 {STATE}/policy {POLICY}"
        # An earlier drop-in wins in OpenSSH, so check what is really in effect.
        verify = "".join(
            f"/usr/sbin/sshd -T | grep -qixF '{key} {value}' "
            f"|| restore 'Another SSH setting overrides {key}.'\n"
            for key, value in (
                line.split(" ", 1) for line in policy.splitlines() if line[0] != "#"
            )
        )
    return (
        f"{_arm(POLICY_ROLLBACK, stage, seconds)}"
        f"{install} || restore 'The policy file could not be changed.'\n"
        "/usr/sbin/sshd -t || restore 'OpenSSH rejected the configuration.'\n"
        f"{verify}"
        "systemctl reload ssh.service || restore 'OpenSSH could not be reloaded.'\n"
    )


def _undo(node: Node, seconds: int) -> str:
    """Return to the previous state, with or without access to the node."""
    if node.run(RESTORE).returncode == 0:
        return "The previous state is active again."
    click.echo(
        f"  No access. Waiting up to {seconds}s for the node to restore itself …"
    )
    deadline = time.monotonic() + seconds + 30
    while time.monotonic() < deadline:
        if _ssh([*node.command(), "true"]).returncode == 0:
            return "The node restored its previous state."
        time.sleep(3)
    return "The node is still unreachable. Use the provider console."


def _prove(node: Node, state: State, script: str, check: str, seconds: int) -> None:
    """Run an armed change and keep it only after fresh logins."""
    click.echo(f"\n{node.name}: changing SSH, automatic rollback in {seconds}s …")
    result = node.run(script)
    if result.returncode and result.returncode != 255:
        raise click.ClickException(f"{node.name}: not changed. {result.stderr.strip()}")
    problem = _login_problem(node, state.hybrid)
    if result.returncode == 255:
        problem = problem or "The connection was lost during the change."
    if problem:
        raise click.ClickException(f"{node.name}: {problem}\n{_undo(node, seconds)}")
    if node.run(CONFIRM.replace("@CHECK@", check)).returncode:
        raise click.ClickException(
            f"{node.name}: the change could not be confirmed in time. "
            f"{_undo(node, seconds)}"
        )
    click.echo("  ✓ Fresh operator and deploy key logins work. Change kept.")


def _change_policy(node: Node, state: State, policy: str | None, seconds: int) -> None:
    check = (
        f"[ ! -e {POLICY} ]" if policy is None else f"cmp -s {STATE}/policy {POLICY}"
    )
    _prove(node, state, _policy_script(policy, seconds), check, seconds)


def _blocker(state: State, problem: str | None) -> str | None:
    if state.pending:
        return "an earlier change is unfinished; retry after its automatic rollback"
    if state.service != "active":
        return "ssh.service is not active"
    if not state.public_keys:
        return "public key login is disabled"
    return problem


def _environment_hosts(inventory: dict, environment: str) -> list[str]:
    """The inventory hosts of one environment, following nested groups."""
    hosts: set[str] = set()
    groups, seen = [environment], set()
    while groups:
        name = groups.pop()
        if name in seen:
            continue
        seen.add(name)
        group = inventory.get(name, {})
        hosts.update(group.get("hosts", []))
        groups.extend(group.get("children", []))
    return sorted(hosts - {"provision-infrastructure"})


@contextmanager
def _nodes(working_directory: str, environment: str) -> Generator[list[Node]]:
    """The project's servers, with its deploy key in a private temporary file."""
    directory = Path(working_directory).resolve()
    shared = ansible.DEFAULT_SHARED_DIR
    require_cluster_owner(directory, "ssh")
    password = ansible.resolve_vault_password(None, working_directory)
    byos = ansible._is_byos(directory)
    if byos:
        env = ansible._ansible_env(directory, shared)
        inventory = ansible._read_inventory(
            directory, ansible.BYOS_INVENTORY, shared, env
        )
    else:
        ansible.setup_ansible(working_directory=working_directory)
        env = ansible._hcloud_env(working_directory, password, environment, shared)
        ansible._ensure_tailnet(directory, environment, shared, env)
        inventory = ansible._read_inventory(
            directory, "inventory.hcloud.yml", shared, env
        )
        # The token already selects the environment's Hetzner project.
        environment = "all"
    hostvars = inventory.get("_meta", {}).get("hostvars", {})
    names = _environment_hosts(inventory, environment)
    if not names:
        raise click.ClickException("No servers found. Nothing was changed.")
    with ansible.byos_private_key_file(working_directory, password) as key:

        def value(name: str, field: str, default: str) -> str:
            return (
                normalize_inventory_value(hostvars.get(name, {}).get(field)) or default
            )

        yield [
            Node(
                name=name,
                host=value(name, "ansible_host", name),
                user=value(name, "ansible_user", "root"),
                port=value(name, "ansible_port", "22"),
                deploy_key=key,
                operator_uses_deploy_key=byos,
            )
            for name in names
        ]


def _survey(nodes: list[Node]) -> list[tuple[Node, State, str | None]]:
    surveyed = []
    for node in nodes:
        state = _inspect(node)
        problem = _login_problem(node, state.hybrid)
        _report(node, state, problem)
        surveyed.append((node, state, problem))
    return surveyed


def _ready(nodes: list[Node]) -> list[tuple[Node, State]]:
    """Survey every node and stop before any change if one is not safe to change."""
    surveyed = _survey(nodes)
    for node, state, problem in surveyed:
        if blocker := _blocker(state, problem):
            raise click.ClickException(f"{node.name}: {blocker}. Nothing was changed.")
    return [(node, state) for node, state, _ in surveyed]


@click.group("ssh")
def ssh():
    """Inspect and harden SSH access to the project's servers."""


def _project_options(command):
    command = click.option(
        "--environment",
        type=click.Choice(["production", "staging"]),
        default="production",
        show_default=True,
    )(command)
    return click.option(
        "--working-directory",
        type=click.Path(exists=True, file_okay=False),
        default="deployment",
        show_default=True,
        help="The project's deployment directory",
    )(command)


@ssh.command("status")
@_project_options
def status(working_directory: str, environment: str) -> None:
    """Show login methods, key exchange and working logins. Changes nothing."""
    with _nodes(working_directory, environment) as nodes:
        _survey(nodes)


@ssh.command("harden")
@_project_options
@click.option("--execute", is_flag=True, help="Apply the previewed change")
@click.option("--revert", is_flag=True, help="Return to the distribution's SSH policy")
@click.option(
    "--rollback-seconds",
    type=click.IntRange(60, 3600),
    default=300,
    show_default=True,
    help="Time after which a node undoes an unconfirmed change",
)
def harden(
    working_directory: str,
    environment: str,
    execute: bool,
    revert: bool,
    rollback_seconds: int,
) -> None:
    """Allow only key logins and hybrid post-quantum key exchange.

    Previews by default. Run it from the cluster owner's project. All servers are
    checked first, then changed one at a time. A server keeps the change only
    after fresh logins with your SSH access and the deploy key; otherwise it
    restores its previous policy by itself. Existing keys stay valid.
    """
    with _nodes(working_directory, environment) as nodes:
        ready = _ready(nodes)
        changes = [
            (node, state, None if revert else _policy(state))
            for node, state in ready
            if _differs(state, revert)
        ]
        if not changes:
            click.echo("\n✓ Nothing to change.")
            return
        if not execute:
            for node, _, policy in changes:
                click.echo(f"\n{node.name}: {POLICY}\n{policy or '(removed)'}")
            click.echo("Preview only. Apply with --execute.")
            return
        for node, state, policy in changes:
            _change_policy(node, state, policy, rollback_seconds)
