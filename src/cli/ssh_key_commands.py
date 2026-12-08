"""``startup ssh`` commands that list, add, rotate and remove login keys.

New keys are always added next to the existing ones. Removing a key uses the same
automatic rollback as ``startup ssh harden``.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import click
import yaml

from cli import ansible_commands as ansible
from cli.ssh_commands import (
    HYBRID_TYPE,
    STATE,
    Node,
    _arm,
    _login_problem,
    _nodes,
    _project_options,
    _prove,
    _ready,
    _ssh,
    ssh,
)

GENERATED_TYPES = {"ed25519": "ssh-ed25519", "hybrid": HYBRID_TYPE}
KEY = re.compile(
    r"(?:^|\s)((?:ssh|ecdsa|sk-ssh|sk-ecdsa)-[a-z0-9@.-]+) ([A-Za-z0-9+/]+={0,2})(?:\s+(.*))?$"
)
LOG_DAYS = 30


@dataclass(frozen=True)
class PublicKey:
    type: str
    blob: str
    comment: str

    @property
    def line(self) -> str:
        return f"{self.type} {self.blob} {self.comment}".strip()

    @property
    def fingerprint(self) -> str:
        digest = hashlib.sha256(base64.b64decode(self.blob)).digest()
        return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")

    def __str__(self) -> str:
        return f"{self.type} {self.fingerprint} {self.comment}".strip()


def _parse_key(line: str) -> PublicKey | None:
    """A public key line, without options and with a harmless comment."""
    match = KEY.search(line.strip())
    if not match or line.lstrip().startswith("#"):
        return None
    kind, blob, comment = match.groups()
    try:
        raw = base64.b64decode(blob, validate=True)
    except binascii.Error:
        return None
    # The key data starts with its own type; this rejects truncated copies.
    if raw[4 : 4 + int.from_bytes(raw[:4], "big")] != kind.encode():
        return None
    return PublicKey(kind, blob, re.sub(r"[^A-Za-z0-9@._+-]+", "_", comment or ""))


def _read_key_file(path: Path) -> PublicKey:
    try:
        lines = path.read_text().strip().splitlines()
    except (OSError, UnicodeError) as exc:
        raise click.ClickException(f"Cannot read {path}.") from exc
    key = _parse_key(lines[0]) if len(lines) == 1 else None
    if key is None:
        raise click.ClickException(
            "Use one OpenSSH public key file (.pub), never a private key."
        )
    return key


# --- Keys on the servers ---


def _locate(node: Node) -> str:
    """Shell code that sets $file to the login user's authorized_keys."""
    return (
        "set -eu\n"
        f"home=$(getent passwd '{node.user}' | cut -d: -f6)\n"
        '[ -n "$home" ]\nfile="$home/.ssh/authorized_keys"\n'
    )


def _remote(node: Node, script: str) -> str:
    result = node.run(script)
    if result.returncode:
        raise click.ClickException(f"{node.name}: {result.stderr.strip()}")
    return result.stdout


def _server_keys(node: Node) -> list[PublicKey]:
    content = _remote(node, _locate(node) + 'cat "$file"\n')
    return [key for line in content.splitlines() if (key := _parse_key(line))]


def _last_logins(node: Node, since: str) -> dict[str, str]:
    """Fingerprint to time of its latest login in the server's log."""
    log = _remote(
        node,
        f"journalctl -u ssh.service --since '{since}' --no-pager -o short-iso "
        "| grep ' Accepted publickey for ' || true\n",
    )
    return {line.split()[-1]: line.split()[0] for line in log.splitlines()}


def _accepted_types(node: Node) -> list[str]:
    output = _remote(
        node,
        "/usr/sbin/sshd -T | grep -i '^pubkeyacceptedalgorithms ' | cut -d' ' -f2\n",
    )
    return output.strip().split(",")


def _require_type(nodes: list[Node], kind: str) -> None:
    # RSA keys sign with other algorithm names than the key type.
    names = {"ssh-rsa": "rsa-sha2-512"}
    for node in nodes:
        if names.get(kind, kind) not in _accepted_types(node):
            hint = " It needs OpenSSH 10.6 or newer." if kind == HYBRID_TYPE else ""
            raise click.ClickException(
                f"{node.name} does not accept {kind} keys.{hint} Nothing was changed."
            )


def _add(node: Node, key: PublicKey) -> None:
    """Append a key once; existing entries and file permissions stay as they are."""
    _remote(
        node,
        _locate(node)
        + f"""if [ ! -e "$file" ]; then
    group=$(id -g '{node.user}')
    install -d -m 0700 -o '{node.user}' -g "$group" "$home/.ssh"
    install -m 0600 -o '{node.user}' -g "$group" /dev/null "$file"
fi
if ! grep -qF -- '{key.blob}' "$file"; then
    if [ -n "$(tail -c1 "$file")" ]; then echo >> "$file"; fi
    echo '{key.line}' >> "$file"
fi
""",
    )
    click.echo(f"  ✓ {node.name}: key installed")


def _removal_script(node: Node, key: PublicKey, seconds: int) -> str:
    rollback = _locate(node) + f'cat {STATE}/keys > "$file"\n'
    stage = (
        f'cp "$file" {STATE}/keys\n'
        f"grep -vF -- '{key.blob}' \"$file\" > {STATE}/remaining\n"
    )
    return (
        _locate(node)
        + _arm(rollback, stage, seconds)
        + f"cat {STATE}/remaining > \"$file\" || restore 'The key could not be removed.'\n"
    )


# --- Keys in the project, used when new servers are created ---


def _key_list(content: str) -> tuple[int, int]:
    """Line range of the `ssh_public_keys` items; other content is never rewritten."""
    lines = content.splitlines()
    try:
        start = lines.index("ssh_public_keys:") + 1
    except ValueError as exc:
        raise click.ClickException(
            "group_vars/all.yml has no `ssh_public_keys:` list. Nothing was changed."
        ) from exc
    end = start
    while end < len(lines) and re.match(r"\s*- |\s+\S", lines[end]):
        end += 1
    return start, end


def _with_key(content: str, key: PublicKey) -> str:
    start, end = _key_list(content)
    lines = content.splitlines()
    if any(key.blob in line for line in lines[start:end]):
        return content
    indent = re.match(r"\s*", lines[start]).group() if end > start else "  "  # ty: ignore
    label = re.sub(r"[^A-Za-z0-9]+", "_", key.comment).strip("_") or "key"
    # A new name per key: Hetzner does not replace a key under an existing name.
    suffix = hashlib.sha256(key.blob.encode()).hexdigest()[:8]
    lines[end:end] = [
        f'{indent}- name: "{{{{ project_name }}}}_{label}_{suffix}"',
        f"{indent}  key: {key.line}",
    ]
    return _checked("\n".join(lines) + "\n", key, present=True)


def _without_key(content: str, key: PublicKey) -> str:
    start, end = _key_list(content)
    lines = content.splitlines()
    items: list[list[str]] = []
    for line in lines[start:end]:
        if line.lstrip().startswith("- ") or not items:
            items.append([])
        items[-1].append(line)
    kept = [item for item in items if not any(key.blob in line for line in item)]
    if len(kept) == len(items):
        return content
    lines[start:end] = [line for item in kept for line in item]
    return _checked("\n".join(lines) + "\n", key, present=False)


def _checked(content: str, key: PublicKey, *, present: bool) -> str:
    entries = yaml.load(content, Loader=yaml.BaseLoader)["ssh_public_keys"] or []
    if any(key.blob in entry["key"] for entry in entries) != present:
        raise click.ClickException(
            "Cannot edit `ssh_public_keys` in group_vars/all.yml. Edit it by hand."
        )
    return content


def _variables(working_directory: str) -> Path:
    return Path(working_directory).resolve() / "group_vars" / "all.yml"


def _planned_variables(working_directory: str, key: PublicKey) -> str | None:
    """The edited project file, or None if the key must stay out of it."""
    if key.type == HYBRID_TYPE:
        # `startup ansible infrastructure` uploads this list to the provider,
        # whose support for the new key type is not established.
        return None
    return _with_key(_variables(working_directory).read_text(), key)


def _write_variables(working_directory: str, content: str | None) -> None:
    if content is None:
        click.echo(
            "  ! Hybrid keys are not written to group_vars/all.yml. Add them again "
            "with `startup ssh add-key` after creating a new server."
        )
        return
    path = _variables(working_directory)
    if path.read_text() != content:
        path.write_text(content)
        click.echo("  ✓ group_vars/all.yml updated. Review and commit it.")


# --- Commands ---


def _execute_option(command):
    return click.option("--execute", is_flag=True, help="Apply the previewed change")(
        command
    )


@ssh.command("keys")
@_project_options
def keys(working_directory: str, environment: str) -> None:
    """List the login keys on the servers and when each was last used."""
    with _nodes(working_directory, environment) as nodes:
        for node in nodes:
            logins = _last_logins(node, f"-{LOG_DAYS} days")
            click.echo(f"\n{node.name}")
            for key in _server_keys(node):
                used = logins.get(key.fingerprint, f"not in the last {LOG_DAYS} days")
                click.echo(f"  {key}\n    last login: {used}")


@ssh.command("add-key")
@click.argument("public_key", type=click.Path(path_type=Path))
@_project_options
@_execute_option
def add_key(
    public_key: Path, working_directory: str, environment: str, execute: bool
) -> None:
    """Allow another computer or person to log in with PUBLIC_KEY (a .pub file).

    Previews by default. Existing keys stay valid.
    """
    key = _read_key_file(public_key)
    with _nodes(working_directory, environment) as nodes:
        _require_type(nodes, key.type)
        variables = _planned_variables(working_directory, key)
        click.echo(f"\nAdd {key}\nto {', '.join(node.name for node in nodes)}")
        if not execute:
            click.echo("Preview only. Apply with --execute.")
            return
        for node in nodes:
            _add(node, key)
        _write_variables(working_directory, variables)
    click.echo("Now log in from the computer that holds the private key.")


def _require_clean_key(directory: Path) -> None:
    """One rotation at a time; Git keeps the previous key for a way back."""
    result = subprocess.run(
        ["git", "status", "--porcelain", "--", "ci_ssh_key"],
        cwd=directory,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode or result.stdout.strip():
        raise click.ClickException(
            "deployment/ci_ssh_key has uncommitted changes or is not in Git. "
            "Commit the current key first. Nothing was changed."
        )


def _generate(kind: str, project: str, directory: Path) -> tuple[Path, PublicKey]:
    path = directory / "ci_key"
    option = "mldsa44-ed25519" if kind == "hybrid" else kind
    comment = f"{project}_ci@github-actions"
    result = _ssh(
        ["ssh-keygen", "-q", "-t", option, "-C", comment, "-N", "", "-f", str(path)]
    )
    if result.returncode:
        raise click.ClickException(
            f"This computer cannot create {kind} keys. Hybrid keys need OpenSSH 10.6 "
            "(macOS: `brew install openssh`). Nothing was changed."
        )
    return path, _read_key_file(path.with_suffix(".pub"))


def _store_deploy_key(working_directory: str, private_key: str) -> None:
    from cli.update_vault_secrets import update_secrets

    password = ansible.resolve_vault_password(None, working_directory)
    directory = str(Path(working_directory).resolve())
    stored, _, wrong_password = update_secrets(
        repo=directory,
        vault_password=password,
        set_file_content=[("ci_ssh_key", private_key)],
    )
    if (
        not stored
        or wrong_password
        or ansible.get_byos_ssh_key(directory, password).strip() != private_key.strip()
    ):
        raise click.ClickException(
            "The new key could not be stored. Restore deployment/ci_ssh_key from Git; "
            "the previous key still works."
        )


@ssh.command("rotate-ci")
@_project_options
@click.option(
    "--type",
    "kind",
    type=click.Choice(sorted(GENERATED_TYPES)),
    default="ed25519",
    show_default=True,
    help="hybrid combines ML-DSA and Ed25519 and needs OpenSSH 10.6 everywhere",
)
@click.option(
    "--runner-confirmed",
    is_flag=True,
    help="Confirm that the CI runner has OpenSSH 10.6 (required for hybrid)",
)
@_execute_option
def rotate_ci(
    working_directory: str,
    environment: str,
    kind: str,
    runner_confirmed: bool,
    execute: bool,
) -> None:
    """Give CI a new deploy key; the previous one stays valid until you remove it.

    Previews by default. The new key is installed and tested on every server
    before it replaces deployment/ci_ssh_key in the vault.
    """
    if kind == "hybrid" and execute and not runner_confirmed:
        raise click.UsageError("--type hybrid requires --runner-confirmed")
    directory = Path(working_directory).resolve()
    _require_clean_key(directory)
    project = ansible._resolve_project_name(directory)
    with (
        _nodes(working_directory, environment) as nodes,
        tempfile.TemporaryDirectory(prefix="startup-ci-key-") as temporary,
    ):
        _require_type(nodes, GENERATED_TYPES[kind])
        ready = _ready(nodes)
        previous = _deploy_key(nodes[0])
        click.echo(f"\nReplace {previous}\nwith a new {kind} deploy key.")
        if not execute:
            click.echo("Preview only. Apply with --execute.")
            return
        path, key = _generate(kind, project, Path(temporary))
        variables = _planned_variables(working_directory, key)
        for node, state in ready:
            _add(node, key)
            renewed = replace(node, deploy_key=str(path))
            if problem := _login_problem(renewed, state.hybrid):
                raise click.ClickException(
                    f"{node.name}: {problem}\nCI keeps its previous key. Remove the "
                    f"unused one with `startup ssh remove-key {key.fingerprint}`."
                )
        _store_deploy_key(working_directory, path.read_text())
        _write_variables(working_directory, variables)
    click.echo(
        f"\n✓ New deploy key: {key}\n"
        "Next: commit and push deployment/, wait for a successful deployment, then\n"
        f"  startup ssh remove-key {previous.fingerprint}"
    )


def _deploy_key(node: Node) -> PublicKey:
    """The public part of the vaulted deploy key."""
    result = _ssh(["ssh-keygen", "-y", "-P", "", "-f", node.deploy_key])
    key = _parse_key(result.stdout)
    if result.returncode or key is None:
        raise click.ClickException("Cannot read the deploy key from the vault.")
    return key


def _removable(
    nodes: list[Node], fingerprint: str, unused_hours: int
) -> tuple[PublicKey, list[Node]]:
    """Find the key and refuse if CI or anybody else still logs in with it."""
    if _deploy_key(nodes[0]).fingerprint == fingerprint:
        raise click.ClickException(
            "This is the current deploy key. Run `startup ssh rotate-ci` first."
        )
    found: dict[str, PublicKey] = {}
    for node in nodes:
        for key in _server_keys(node):
            if key.fingerprint == fingerprint:
                found[node.name] = key
    if not found:
        raise click.ClickException("No server has this key. List them with `keys`.")
    for node in nodes:
        used = _last_logins(node, f"-{unused_hours} hours") if unused_hours else {}
        if fingerprint in used:
            raise click.ClickException(
                f"{node.name}: this key logged in at {used[fingerprint]}. Find out who "
                f"uses it and retry after {unused_hours} hours without a login. "
                "Nothing was changed."
            )
    key = next(iter(found.values()))
    return key, [node for node in nodes if node.name in found]


@ssh.command("remove-key")
@click.argument("fingerprint")
@_project_options
@click.option(
    "--unused-hours",
    type=click.IntRange(0, 24 * LOG_DAYS),
    default=24,
    show_default=True,
    help="Refuse if the key logged in within this time; 0 skips the check",
)
@click.option(
    "--rollback-seconds",
    type=click.IntRange(60, 3600),
    default=300,
    show_default=True,
    help="Time after which a server undoes an unconfirmed change",
)
@_execute_option
def remove_key(
    fingerprint: str,
    working_directory: str,
    environment: str,
    unused_hours: int,
    rollback_seconds: int,
    execute: bool,
) -> None:
    """Remove the login key with FINGERPRINT (SHA256:…, see `startup ssh keys`).

    Previews by default. A server keeps the change only after fresh logins with
    your SSH access and the deploy key; otherwise it restores the key by itself.
    """
    with _nodes(working_directory, environment) as nodes:
        key, affected = _removable(nodes, fingerprint, unused_hours)
        ready = _ready(affected)
        variables = _without_key(_variables(working_directory).read_text(), key)
        click.echo(f"\nRemove {key}\nfrom {', '.join(node.name for node in affected)}")
        if not execute:
            click.echo("Preview only. Apply with --execute.")
            return
        for node, state in ready:
            script = _removal_script(node, key, rollback_seconds)
            check = (
                f"{_locate(node)}if grep -qF -- '{key.blob}' \"$file\"; then exit 1; fi"
            )
            _prove(node, state, script, check, rollback_seconds)
        _write_variables(working_directory, variables)
