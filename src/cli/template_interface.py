"""Preserve project-owned Factory commands through a template rename."""

from pathlib import Path

import click
from copier.main import Worker

CURRENT = "factory-interface.yaml"
LEGACY = "startup-interface.yaml"


def protected_interface(project: Path, source: str, version: str) -> tuple[str, ...]:
    old, new = project / LEGACY, project / CURRENT
    if old.is_symlink() or new.is_symlink() or (old.exists() and new.exists()):
        raise click.ClickException(f"Keep one regular Factory contract: {CURRENT}.")
    if new.is_file():
        return (CURRENT, LEGACY)
    if old.is_file():
        with Worker(src_path=source, vcs_ref=version, skip_tasks=True, quiet=True) as w:
            root = w.template.local_abspath
            if any((path / CURRENT).is_file() for path in (root, root / "template")):
                return (CURRENT, LEGACY)
    return ()
