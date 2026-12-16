"""Refuse to retire a workspace runtime before the Hub has saved its files."""

import hashlib
from pathlib import Path

import click


def digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def check_import(project: Path, *, dry_run: bool) -> None:
    old = project / "sprowi"
    if (
        not (project / ".startup-factory.yml").is_file()
        or not (old / "cli.mjs").exists()
    ):
        return
    if dry_run:
        click.echo("Import your legacy workspace into Factory Hub before applying.")
        return
    archive = project / ".factory-hub/sprowi/legacy"
    if old.is_symlink() or archive.resolve() != archive or not archive.is_dir():
        raise click.ClickException(
            "Back up local files and run startup factory onboard --project-dir . --upgrade-hub "
            "or the Hub's scripts/migrate-sprowi.py . --apply before updating."
        )
    for source in old.rglob("*"):
        target = archive / source.relative_to(old)
        if source.is_dir() and not source.is_symlink():
            continue
        if (
            source.is_symlink()
            or not source.is_file()
            or target.resolve() != target
            or not target.is_file()
            or digest(source) != digest(target)
        ):
            raise click.ClickException(
                "Legacy files differ from the Hub import. Stop scheduled jobs "
                "and reconcile the private backup before retrying."
            )
