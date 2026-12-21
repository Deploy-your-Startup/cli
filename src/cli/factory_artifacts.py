"""Select private planning storage at onboarding, independently of application repositories."""

import hashlib
import json
import re
import sys
from pathlib import Path

import click

from cli.factory_git import gh, github_login


def repository(owner: str, registry: dict, existing: dict | None) -> dict:
    if (
        not re.fullmatch(r"[a-zA-Z0-9-]+", owner)
        or github_login().lower() != owner.lower()
    ):
        raise click.ClickException("Sign in to GitHub as the confirmed Factory owner.")
    target = owner + "/factory-artifacts"
    excluded = [registry.get("evidence_repo") or ""] + [
        row["repo"] for row in registry["projects"]
    ]
    if any(
        item.removesuffix(".git")
        .lower()
        .replace("git@github.com:", "")
        .removeprefix("https://github.com/")
        == target.lower()
        for item in excluded
    ):
        raise click.ClickException(
            "Keep artifacts separate from startup and screenshot repositories."
        )
    result = gh("api", "repos/" + target)
    if result.returncode and not existing and "HTTP 404" in result.stderr:
        if gh("repo", "create", target, "--private", "--add-readme").returncode:
            raise click.ClickException(
                "Could not create the private artifact repository."
            )
        result = gh("api", "repos/" + target)
    if result.returncode:
        raise click.ClickException("Cannot verify the private artifact repository.")
    info = json.loads(result.stdout)
    if (
        info.get("full_name", "").lower() != target.lower()
        or info.get("visibility") != "private"
        or not info.get("permissions", {}).get("push")
        or info.get("fork")
        or info.get("archived")
        or not isinstance(info.get("id"), int)
        or (existing and info["id"] != existing["id"])
    ):
        raise click.ClickException(
            "Expected the same private, writable artifact repository."
        )
    return {"type": "github", "repository": info["full_name"], "id": info["id"]}


def selection(
    hub: Path, registry: dict, mode: str | None, owner: str | None, interactive: bool
) -> dict | None:
    key = hashlib.sha256(str(hub.resolve()).encode()).hexdigest()
    directory = Path.home() / ".local/share/startup/artifact-bindings"
    path = directory / (key + ".json")
    saved = json.loads(path.read_text()) if path.exists() else None
    if saved:
        if mode and mode != saved["type"]:
            raise click.ClickException(
                "This Factory already has a different artifact store."
            )
        mode = saved["type"]
    if not mode and interactive and sys.stdin.isatty():
        mode = click.prompt(
            "Where should approved planning files be stored?",
            type=click.Choice(["local", "github"]),
            default="local",
        )
    if mode is None:
        return None
    selected: dict = {"type": "local"}
    if mode == "github":
        login = github_login()
        expected = saved["repository"].split("/")[0] if saved else owner or login
        if not login or not expected or login.lower() != expected.lower():
            raise click.ClickException(
                "Sign in as the Factory owner before configuring GitHub artifacts."
            )
        if not saved and interactive and sys.stdin.isatty():
            click.confirm(
                f"Use private {expected}/factory-artifacts for approved planning files?",
                abort=True,
            )
        selected = repository(expected, registry, saved)
    if not saved:
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        with path.open("x") as stream:
            json.dump(selected, stream)
    return selected
