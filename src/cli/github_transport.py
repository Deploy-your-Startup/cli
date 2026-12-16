"""Resolve a Git transport for the active GitHub.com login before provisioning."""

import os
import re
import shutil
import subprocess

import click

from cli import wizard_output as ui

STATUS = ["gh", "auth", "status", "--hostname", "github.com", "--active"]
SCOPES = "repo,workflow,read:packages,write:packages"


def status():
    return subprocess.run(STATUS, capture_output=True, text=True, check=False)


def supports_packages(output):
    return "'read:packages'" in output or "'write:packages'" in output


def matching_ssh_login():
    from cli.factory_git import github_login

    if not shutil.which("ssh") or os.getenv("GIT_SSH_COMMAND") or os.getenv("GIT_SSH"):
        return False
    login = github_login()
    if not login:
        return False
    try:
        result = subprocess.run(
            [
                "ssh",
                "-T",
                "-o",
                "BatchMode=yes",
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                "ConnectTimeout=5",
                "git@github.com",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    match = re.search(
        r"^Hi ([\w-]+)! You've successfully authenticated,",
        result.stderr + result.stdout,
        re.M,
    )
    return bool(result.returncode == 1 and match and match[1].lower() == login.lower())


def transport(output):
    if not supports_packages(output):
        return None
    if "'workflow'" in output:
        return "https"
    if matching_ssh_login():
        return "ssh"
    return None


def connect(*, unattended):
    result = status()
    route = None if result.returncode else transport(result.stdout + result.stderr)
    if route:
        ui.info(f"GitHub workflow push via {route.upper()}")
        return route
    from cli.factory_git import github_login

    previous = github_login() if not result.returncode else None
    action = "login" if result.returncode else "refresh"
    command = ["gh", "auth", action, "-h", "github.com", "-s", SCOPES]
    if action == "login":
        command.extend(["--web", "--git-protocol", "https"])
    if os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN"):
        raise click.ClickException(
            "Check GH_TOKEN or GITHUB_TOKEN. The active token needs repo, workflow "
            "and read:packages or write:packages. No browser login can replace an environment token."
        )
    if unattended or subprocess.run(command, check=False).returncode:
        raise click.ClickException(
            "GitHub authorization required. Run " + " ".join(command)
        )
    if previous and github_login().lower() != previous.lower():
        raise click.ClickException(
            "GitHub account changed during authorization. Repeat onboarding."
        )
    return connect(unattended=True)


def bind_origin(ctx):
    """Override gh's preferred protocol only in the new application repository."""
    from cli.sync_commands import _run_command

    prefix = (
        "git@github.com:" if ctx.github_transport == "ssh" else "https://github.com/"
    )
    _run_command(
        ["git", "remote", "set-url", "origin", f"{prefix}{ctx.full_repo}.git"],
        cwd=ctx.project_dir,
    )
    if ctx.github_transport == "https":
        key = "credential.https://github.com.helper"
        for op, value in [("--replace-all", ""), ("--add", "!gh auth git-credential")]:
            _run_command(
                ["git", "config", "--local", op, key, value], cwd=ctx.project_dir
            )
