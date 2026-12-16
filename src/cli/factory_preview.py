"""Opt-in local action slot, using the same installed runtime as the Hub."""

import hashlib
import re
import subprocess
from pathlib import Path

import click


def start_preview(root: Path, env: dict[str, str]) -> None:
    marker = root / ".local/preview-port"
    port = env.get("FACTORY_PREVIEW_PORT")
    if port is None and not marker.exists():
        return
    if port is None:
        port = marker.read_text().strip()
    if not re.fullmatch("[0-9]{4,5}", port) or not 1024 <= int(port) <= 65535:
        raise click.ClickException(
            "FACTORY_PREVIEW_PORT must be between 1024 and 65535."
        )
    port = str(int(port))
    command = ["docker", "compose", "--env-file", ".local/compose.env"]
    # Reuse the installed image without copying worker mounts or credentials.
    images = subprocess.check_output(
        [*command, "images", "-q", "worker"], cwd=root, env=env, text=True
    ).split()
    if len(set(images)) != 1 or not re.fullmatch(
        "(sha256:)?[0-9a-f]{12,64}", images[0]
    ):
        raise click.ClickException("Expected one installed Factory worker image.")
    overlay = root / ".local/preview-runtime.yaml"
    key = hashlib.sha256(str(root.resolve()).encode()).digest()
    subnet = f"10.{200 + key[0] % 50}.{key[1]}.{(key[2] % 16) * 16}/28"
    overlay.write_text(
        "services:\n  preview:\n    build: !reset null\n"
        f"    image: '{images[0]}'\n    pull_policy: never\n"
        f"networks:\n  preview_only:\n    ipam:\n      config: [{{subnet: {subnet}}}]\n"
    )
    subprocess.run(
        [
            *command,
            "-f",
            "compose.preview.yaml",
            "-f",
            str(overlay),
            "up",
            "-d",
            "--no-build",
            "--wait",
            "preview",
        ],
        cwd=root,
        env=dict(
            env,
            FACTORY_PREVIEW_PORT=port,
            COMPOSE_PROJECT_NAME=env["COMPOSE_PROJECT_NAME"] + "-preview",
        ),
        check=True,
    )
    marker.write_text(port)
