"""Start the pinned private Factory pilot for GitHub accounts with access."""

import json
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

import click
import yaml

REPOSITORY = "Deploy-your-Startup/startup-factory-hub"
LEGACY_REPOSITORY = "Deploy-your-Startup/startup-factory"
REVISION = "58a8c388a3de4a65bf8ed659a7624cd4902aadc8"
PLAYBOOK_REVISION = "0199416526300f77a23e399a2026e8d2d3d23351"
LOCAL_URL = "http://127.0.0.1:8787"


def compose_label(key: str) -> str:
    result = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            '{{index .Config.Labels "com.docker.compose.project.' + key + '"}}',
            "startup-factory-ui-1",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def running_checkout() -> Path | None:
    if not shutil.which("docker"):
        return None
    directory = compose_label("working_dir")
    if not directory:
        return None
    root = Path(directory)
    remote = subprocess.run(
        ["git", "-C", str(root), "remote", "get-url", "origin"],
        check=False,
        capture_output=True,
        text=True,
    )
    if remote.stdout.strip().replace(
        "git@github.com:", "https://github.com/"
    ).removesuffix(".git") not in {
        f"https://github.com/{REPOSITORY}",
        f"https://github.com/{LEGACY_REPOSITORY}",
    }:
        raise click.ClickException(
            "A different local installation already owns the startup-factory Compose project."
        )
    return root


def available() -> bool:
    if running_checkout():
        return True
    result = subprocess.run(
        ["gh", "api", f"repos/{REPOSITORY}", "--silent"],
        check=False,
        capture_output=True,
    )
    if result.returncode and b"404" not in result.stderr:
        raise click.ClickException(
            "Could not check Factory app access. Check gh auth status and retry."
        )
    return result.returncode == 0


def checkout() -> Path:
    root = running_checkout() or Path.home() / ".local/share/startup/factory-app"
    if not root.exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["gh", "repo", "clone", REPOSITORY, str(root), "--", "--no-checkout"],
            check=True,
        )
        subprocess.run(["git", "checkout", "--detach", REVISION], cwd=root, check=True)
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()
    if head != REVISION:
        raise click.ClickException(
            f"Factory checkout {root} must be at {REVISION}. Existing files preserved."
        )
    return root.resolve()


def compose_environment(root: Path) -> dict[str, str]:
    local = root / ".local"
    local.mkdir(mode=0o700, exist_ok=True)
    config = local / "onboard-compose.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "services": {
                    "ui": {
                        "user": f"{os.getuid()}:{os.getgid()}",
                        "environment": {
                            "FACTORY_LOCAL_UI_KEY_FILE": "/run/factory-ui-key"
                        },
                        "volumes": [
                            "./.local/compose/native-ui-token:/run/factory-ui-key:ro"
                        ],
                    }
                }
            }
        )
    )
    files = [
        path
        for path in compose_label("config_files").split(",")
        if path and Path(path) != config
    ]
    base = os.pathsep.join(files) or "compose.yaml"
    return dict(os.environ, COMPOSE_FILE=base + os.pathsep + str(config))


def playbook(hub: Path, root: Path) -> Path:
    if (hub / "factory.yaml").is_file():
        return hub / "factory.yaml"
    target = root / ".local" / f"portfolio-{PLAYBOOK_REVISION}.yaml"
    if not target.is_file():
        source = f"repos/Deploy-your-Startup/startup-factory-template/contents/template/factory.yaml?ref={PLAYBOOK_REVISION}"
        content = subprocess.check_output(
            ["gh", "api", source, "-H", "Accept: application/vnd.github.raw+json"]
        )
        target.write_bytes(content)
    return target


def launch(hub: Path) -> None:
    try:
        root = checkout()
        env = compose_environment(root)
        binding = root / ".local/onboard-hub.json"
        if binding.exists() and json.loads(binding.read_text()) != str(hub.resolve()):
            raise click.ClickException(
                "This local Factory is already connected to a different portfolio."
            )
        binding.write_text(json.dumps(str(hub.resolve())))
        subprocess.run(
            [sys.executable, "scripts/start-compose.py"], cwd=root, env=env, check=True
        )
        subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                "--python",
                "3.12",
                "--with-requirements",
                "requirements.txt",
                "scripts/onboard-portfolio.py",
                "--hub",
                str(hub),
                "--playbook",
                str(playbook(hub, root)),
            ],
            cwd=root,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise click.ClickException(
            "Local Factory setup failed. Check Docker, GitHub access and the error above, then repeat onboarding."
        ) from exc
    click.echo(
        f"Factory ready: {LOCAL_URL}. Choose your model provider in the browser."
    )
    webbrowser.open(LOCAL_URL + "/?setup=model")
