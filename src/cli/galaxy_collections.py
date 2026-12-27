"""Install the Ansible collections of a project, also while Ansible Galaxy is down."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

import click
import yaml

# Official sources of the collections the shared roles need. Their only further
# dependency ships with the `ansible` package, so no lookup in Galaxy is left.
GITHUB_COLLECTIONS = frozenset(
    {"community.general", "hetzner.hcloud", "kubernetes.core"}
)
GITHUB_SOURCE = "https://github.com/ansible-collections"
EXACT_VERSION = re.compile(r"\d+\.\d+\.\d+")
# Server errors and failed connections. Anything else, such as an unknown
# version, is a real answer from Galaxy and must stay visible.
GALAXY_OUTAGE = re.compile(
    r"HTTP Code: 5\d\d|Unknown error when attempting to call Galaxy"
)


def _run(
    command: list[str], cwd: Path, *, capture_stdout: bool = False
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    env.pop("VIRTUAL_ENV", None)
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE if capture_stdout else None,
        stderr=subprocess.PIPE,
        check=False,
    )


def install(galaxy: list[str], requirements: Path, cwd: Path) -> None:
    """Install from Galaxy, or from GitHub in the same versions if Galaxy is down."""
    command = [*galaxy, "collection", "install", "-r", str(requirements)]
    result = _run(command, cwd)
    if result.stderr:
        click.echo(result.stderr.rstrip(), err=True)
    if result.returncode == 0:
        return
    if not GALAXY_OUTAGE.search(result.stderr):
        raise click.ClickException(f"Command failed: {' '.join(command)}")
    _install_from_github(galaxy, _pinned_versions(requirements), cwd)


def _pinned_versions(requirements: Path) -> dict[str, str]:
    """The collections to fetch. Refuse a partial or a guessed replacement."""
    document = yaml.safe_load(requirements.read_text())
    entries = document.get("collections") if isinstance(document, dict) else None
    versions: dict[str, str] = {}
    unsupported = []
    for entry in entries or []:
        name = entry.get("name") if isinstance(entry, dict) else entry
        version = str(entry.get("version", "")) if isinstance(entry, dict) else ""
        plain = isinstance(entry, dict) and entry.keys() <= {"name", "version"}
        if plain and name in GITHUB_COLLECTIONS and EXACT_VERSION.fullmatch(version):
            versions[name] = version
        else:
            unsupported.append(f"{name} {version}".strip())
    if unsupported or not versions:
        raise click.ClickException(
            "Ansible Galaxy is unavailable. There is no GitHub fallback for: "
            f"{', '.join(unsupported) or requirements}. Try again later."
        )
    return versions


def _install_from_github(
    galaxy: list[str], versions: dict[str, str], cwd: Path
) -> None:
    click.echo(
        "Ansible Galaxy is unavailable. Installing the same versions from GitHub ..."
    )
    with tempfile.TemporaryDirectory(prefix="startup-collections-") as directory:
        sources = [
            _checkout(Path(directory), name, version)
            for name, version in versions.items()
        ]
        # Without --no-deps, Ansible would ask Galaxy again.
        command = [*galaxy, "collection", "install", "--no-deps", *map(str, sources)]
        result = _run(command, cwd)
        if result.returncode:
            raise click.ClickException(
                f"Command failed: {' '.join(command)}\n{result.stderr.strip()}"
            )


def _checkout(directory: Path, name: str, version: str) -> Path:
    target = directory / name
    url = f"{GITHUB_SOURCE}/{name}.git"
    result = _run(
        [
            "git",
            "clone",
            "--quiet",
            "--depth",
            "1",
            "--branch",
            version,
            url,
            str(target),
        ],
        directory,
        capture_stdout=True,
    )
    if result.returncode:
        raise click.ClickException(
            f"Ansible Galaxy is unavailable and {name} {version} could not be "
            f"downloaded from {url}.\n{result.stderr.strip()}"
        )
    metadata = yaml.safe_load((target / "galaxy.yml").read_text())
    found = f"{metadata['namespace']}.{metadata['name']} {metadata['version']}"
    if found != f"{name} {version}":
        raise click.ClickException(
            f"{url} contains {found} at tag {version}, expected {name} {version}."
        )
    return target
