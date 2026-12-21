"""Use native OpenSSH for negotiation and expose only known algorithm labels."""

import hashlib
import os
import re
import subprocess
from functools import cache
from pathlib import Path

import click

HYBRIDS = (
    "mlkem768x25519-sha256",
    "sntrup761x25519-sha512",
    "sntrup761x25519-sha512@openssh.com",
)


@cache
def supported_kex() -> list[str]:
    try:
        result = subprocess.run(
            ["ssh", "-Q", "kex"], capture_output=True, timeout=10, check=True
        )
    except (OSError, subprocess.SubprocessError):
        raise click.ClickException(
            "Cannot query OpenSSH key exchange support."
        ) from None
    return result.stdout.decode("ascii").splitlines()


def kex_options() -> list[str]:
    mode = os.getenv("STARTUP_SSH_PQ", "required")
    if mode == "preferred":
        return []
    if mode not in ("required", "mlkem-only"):
        raise click.ClickException(
            "STARTUP_SSH_PQ must be required, mlkem-only or preferred."
        )
    allowed = HYBRIDS[:1] if mode == "mlkem-only" else HYBRIDS
    available = [name for name in allowed if name in supported_kex()]
    if not available:
        raise click.ClickException(
            "Update OpenSSH to support the requested hybrid key exchange."
        )
    return ["-o", "KexAlgorithms=" + ",".join(available)]


def ci_key_options() -> list[str]:
    kind = os.getenv("STARTUP_CI_KEY_TYPE", "rsa4096")
    if kind == "rsa4096":
        return ["-t", "rsa", "-b", "4096"]
    if kind == "mldsa44-ed25519":
        return ["-t", kind]
    raise click.ClickException(
        "STARTUP_CI_KEY_TYPE must be rsa4096 or mldsa44-ed25519."
    )


def audit_context(context: str, identity: Path | None = None) -> None:
    """Authenticate afresh, bypassing control sockets and avoiding remote data."""
    from cli.kube_access import ssh_command
    from cli.kube_credentials import public_state, read_state

    key = hashlib.sha256(context.encode()).hexdigest()[:16]
    state = Path.home() / ".kube" / "startup" / f"{key}.yml"
    settings = public_state(read_state(state))
    destination = f"{settings['ssh_user']}@{settings['host']}"
    if settings["context"] != context or destination.startswith("-"):
        raise click.ClickException("Invalid managed SSH context.")
    if identity:
        settings["identity"] = str(identity.resolve())
    command = [
        *ssh_command(settings),
        *(
            ["-F", "none", "-o", "PreferredAuthentications=publickey"]
            if identity
            else []
        ),
        "-S",
        "none",
        "-vvv",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "UpdateHostKeys=no",
        destination,
        "true",
    ]
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=25,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise click.ClickException(
            "SSH check failed. Verify host trust, access and hybrid support."
        ) from None
    log = result.stderr.decode(errors="replace").replace("\r", "")
    kex = _label(log, "kex: algorithm: ")
    click.echo(f"SSH key exchange: {kex}")
    click.echo("Server signature: " + _label(log, "kex: host key algorithm: "))
    click.echo(
        "Login signature: " + _label(log, "sign_and_send_pubkey: signing using ")
    )
    if kex not in HYBRIDS:
        raise click.ClickException("No verified hybrid key exchange.")


def _label(log: str, prefix: str) -> str:
    matches = re.findall(
        r"^debug[123]: " + re.escape(prefix) + r"([a-z0-9.@-]+)(?: |$)", log, re.M
    )
    return matches[-1] if matches else "unknown"


def ansible_policy(env: dict[str, str], directory: Path) -> None:
    """Apply the same allowlist to local plays, preserving custom transport flags."""
    import shlex

    options = kex_options()
    if options:
        env["ANSIBLE_SSH_COMMON_ARGS"] = (
            shlex.join(options) + " " + env.get("ANSIBLE_SSH_COMMON_ARGS", "")
        ).strip()
    options = []
    pins = directory / "ssh_known_hosts"
    if (
        pins.exists()
        or pins.is_symlink()
        or env.get("STARTUP_SSH_REQUIRE_PINS") == "true"
    ):
        if pins.is_symlink() or not pins.is_file() or not pins.stat().st_size:
            raise click.ClickException(
                "Expected a verified deployment/ssh_known_hosts file."
            )
        options.extend(
            [
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                f'UserKnownHostsFile="{pins.absolute()}"',
                "-o",
                "GlobalKnownHostsFile=/dev/null",
                "-o",
                "UpdateHostKeys=no",
            ]
        )
        env["ANSIBLE_HOST_KEY_CHECKING"] = "True"
    if options:
        previous = env.get(
            "ANSIBLE_SSH_ARGS",
            "-C -o ControlMaster=auto -o ControlPersist=60s",
        )
        env["ANSIBLE_SSH_ARGS"] = shlex.join(options) + " " + previous
