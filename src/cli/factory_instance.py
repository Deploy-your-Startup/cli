"""Keep every local portfolio on its own Compose network, volume and loopback port."""

import hashlib
import json
import os
import socket
from pathlib import Path

import click


def select_root(hub: Path, primary: Path, *, upgrade: bool) -> Path:
    owner = str(hub.resolve())
    key = hashlib.sha256(owner.encode()).hexdigest()
    isolated = Path.home() / ".local/share/startup/instances" / key
    marker = primary / ".local/onboard-hub.json"
    if isolated.exists():
        return isolated
    review = primary / ".local/portfolio-review.json"
    if (marker.exists() and json.loads(marker.read_text()) != owner) or (
        review.exists() and json.loads(review.read_text())["hub"] != owner
    ):
        if upgrade:
            raise click.ClickException(
                "This local Factory belongs to a different portfolio."
            )
        return isolated
    return primary


def instance_settings(root: Path) -> tuple[str, int]:
    if root.parent != Path.home() / ".local/share/startup/instances":
        return "startup-factory", 8787
    path = root / ".local/ui-port"
    project = "startup-factory-" + root.name[:16]
    if path.exists():
        port = int(path.read_text())
        if not 1024 <= port <= 65535 or port == 8787:
            raise click.ClickException("Invalid saved Factory port.")
        return project, port
    for port in range(8788, 8888):
        with socket.socket() as listener:
            try:
                listener.bind(("127.0.0.1", port))
            except OSError:
                continue
            path.write_text(str(port))
            return project, port
    raise click.ClickException("No free local Factory port.")


def local_sources(root: Path, hub: Path) -> bool:
    """Retain the original source mode when reopening a connected portfolio."""
    from cli.factory_commands import registry_document

    marker = root / ".local/local-checkouts"
    if (
        not marker.exists()
        and not (root / ".local/onboard-hub.json").exists()
        and not registry_document(hub)[1]["projects"]
        and not os.environ.get("FACTORY_GITHUB_TOKEN")
    ):
        marker.touch()
    return marker.exists()


def source_mounts(hub: Path) -> dict:
    directory = hub.resolve() / "projects/startups"
    if directory.resolve() != directory:
        raise click.ClickException("Factory startup folder must not be a symlink.")
    directory.mkdir(exist_ok=True, parents=True)
    return {
        service: {
            "volumes": [
                {
                    "type": "bind",
                    "source": str(directory),
                    "target": str(directory),
                    "read_only": True,
                }
            ]
        }
        for service in ("worker", "control")
    }
