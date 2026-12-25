"""Private, host-key checked SSH transport. Suppress all raw provider output."""

import ipaddress
import re
import subprocess
from pathlib import Path

import click

from cli import tailnet


def validate(host: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,61}[a-z0-9]|[a-z]", host):
        raise click.ClickException("Use the short Tailscale DNS name of the VM.")


def target(host: str) -> list[str]:
    validate(host)
    binary = tailnet.tailscale_binary()
    status = (tailnet.read_status(binary) if binary else None) or {}
    peers = [
        peer
        for peer in (status.get("Peer") or {}).values()
        if peer.get("DNSName", "").split(".")[0].lower() == host and peer.get("Online")
    ]
    if status.get("BackendState") != "Running" or len(peers) != 1:
        raise click.ClickException(
            "Connect Tailscale and check that exactly one matching VM is online."
        )
    addresses = [
        ip
        for ip in peers[0].get("TailscaleIPs", [])
        if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10")
    ]
    if len(addresses) != 1:
        raise click.ClickException("No unique Tailscale IPv4 address for this VM.")
    return [
        "ssh",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ForwardX11=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        f"HostName={addresses[0]}",
        "-o",
        f"HostKeyAlias={host}",
        f"root@{host}",
    ]


def run(
    ssh: list[str],
    command: str,
    *,
    payload: bytes | None = None,
    archive: Path | None = None,
) -> bytes:
    try:
        if archive:
            with archive.open("rb") as stream:
                return subprocess.run(
                    [*ssh, command],
                    stdin=stream,
                    capture_output=True,
                    check=True,
                    timeout=1800,
                ).stdout
        return subprocess.run(
            [*ssh, command],
            input=payload or b"",
            capture_output=True,
            check=True,
            timeout=600,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.CalledProcessError) and exc.returncode == 255:
            raise click.ClickException(
                "Private SSH failed. Check the trusted host key and root access."
            ) from None
        raise click.ClickException(
            "Remote step failed. Inspect the VM privately and retry the same command."
        ) from None
