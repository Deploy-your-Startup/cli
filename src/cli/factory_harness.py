"""Run project commands with the shared Factory engine, independent of onboarding."""

import os
import subprocess
import tempfile
from pathlib import Path

import click

from cli.factory_app import REPOSITORY, REVISION
from cli.template_interface import CURRENT, LEGACY

# Local commands and the installed Hub must accept the same station settings.
ENGINE = REVISION


def engine_path() -> Path:
    cache = Path.home() / ".local/share/startup/factory-engines"
    target = cache / ENGINE
    if target.is_dir():
        return target
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        root = Path(tmp) / "engine"
        root.mkdir()
        for args in (
            ["init", "-q"],
            [
                "fetch",
                "-q",
                "--depth=1",
                f"https://github.com/{REPOSITORY}.git",
                ENGINE,
            ],
            ["checkout", "-q", "--detach", ENGINE],
        ):
            subprocess.run(["git", *args], cwd=root, check=True)
        try:
            root.rename(target)
        except OSError:
            if not target.is_dir():  # A concurrent first invocation may have won.
                raise
    return target


def invoke(station: str, *args: str) -> None:
    repo = Path.cwd()
    if not (repo / ".git").exists() or not (repo / "factory.yaml").is_file():
        raise click.ClickException("Run from the startup Git root with factory.yaml.")
    if sum((repo / name).is_file() for name in (CURRENT, LEGACY)) != 1:
        raise click.ClickException(
            f"Keep exactly one project interface in the Git root ({CURRENT} or {LEGACY})."
        )
    try:
        root = engine_path()
        result = subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                "--python",
                "3.12",
                "--with-requirements",
                "requirements.txt",
                "python",
                "-E",
                "-s",
                "-m",
                "windmill_factory.harness",
                "--repo",
                str(repo),
                f"--station={station}",
                "--",
                *args,
            ],
            cwd=root,
            env={**os.environ, "FACTORY_CONFIG_FILE": str(root / "factory.yaml")},
            check=False,
        )
    except subprocess.CalledProcessError as exc:
        raise click.ClickException(
            "Could not prepare the Factory engine. Check Git and GitHub access."
        ) from exc
    except OSError as exc:
        raise click.ClickException(str(exc)) from exc
    raise click.exceptions.Exit(result.returncode)


def station_option(func):
    return click.option(
        "--station",
        default="specify",
        show_default=True,
        help="Agent station in the feature workflow.",
    )(func)


def skill_id(name: str) -> str:
    return name if name.startswith("skills.") else f"skills.{name}"


@click.group()
def skills():
    """Inspect and load Git-backed project skills locally."""


@skills.command("list")
@station_option
def list_skills(station: str):
    """Show required and optional packages and allowed actions as JSON."""
    invoke(station, "list")


@skills.command()
@click.argument("skill")
@station_option
def activate(station: str, skill: str):
    """Print SKILL.md and its file list for this invocation."""
    invoke(station, "activate", skill_id(skill))


@skills.command()
@click.argument("skill")
@click.argument("path")
@station_option
def read(station: str, skill: str, path: str):
    """Read a text file relative to a skill package at HEAD."""
    invoke(station, "read", skill_id(skill), path)


@click.group()
def actions():
    """Inspect and run approved project actions locally."""


@actions.command("list")
@station_option
def list_actions(station: str):
    """Show allowed actions and their station's skill catalog as JSON."""
    invoke(station, "list")


@actions.command()
@click.argument("action")
@station_option
def run(station: str, action: str):
    """Execute a named action in the working tree. Only run trusted code."""
    invoke(station, "run", action)
