"""Start the pinned Startup Factory Hub."""

import hashlib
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
REVISION = "838e5a1d7d49c9fc3363b3539c762515039056f5"
# Only Hub revisions pinned by these CLI releases can be upgraded in place.
UPGRADE_FROM = frozenset(
    {
        "bfbe803043cabbed67626f8210bbaf3047811a2a",  # Hub v2026.12.13.12
        "4ff4a3268746241514b767d045c7827b1c6f5adb",  # Hub v2026.12.13.11
        "794f84427976ef6baf93c11478b37391bee1596c",  # v0.1.66
        "d4db51526170a2928513f4f7e743422affd944a1",  # v0.1.65
        "4ad95de327f1506a18bd1c229a774967b1a9562b",  # v0.1.63
        "9b36660bd04111f2ed3cb51a1c1b7d12002dbf4c",  # v0.1.64
    }
)
UPGRADE_HINT = (
    "Run startup factory onboard --upgrade-hub from your existing Factory folder "
    "to upgrade the local Hub and keep its data."
)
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
    verify_origin(root)
    return root


def verify_origin(root: Path) -> None:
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


def upgrade_checkout(root: Path, previous: str) -> None:
    verify_origin(root)
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=all"], cwd=root
    ):
        raise click.ClickException(
            f"Hub checkout {root} has local changes. Existing files preserved."
        )
    for args in (
        ["fetch", "--no-tags", f"https://github.com/{REPOSITORY}.git", REVISION],
        ["merge-base", "--is-ancestor", previous, REVISION],
        ["checkout", "--no-overwrite-ignore", "--detach", REVISION],
    ):
        subprocess.run(["git", *args], cwd=root, check=True)


def checkout(hub: Path, *, upgrade: bool = False) -> Path:
    root = running_checkout() or Path.home() / ".local/share/startup/factory-app"
    binding = root / ".local/onboard-hub.json"
    if binding.exists() and json.loads(binding.read_text()) != str(hub.resolve()):
        raise click.ClickException(
            "This local Factory is already connected to a different portfolio."
        )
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
        if head not in UPGRADE_FROM:
            raise click.ClickException(
                f"Factory checkout {root} must be at {REVISION}. Existing files preserved."
            )
        if not upgrade:
            raise click.ClickException(UPGRADE_HINT)
        upgrade_checkout(root, head)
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


def sync_portfolio(hub: Path, root: Path, options: tuple[str, ...] = ()) -> None:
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
            *options,
        ],
        cwd=root,
        check=True,
    )


def sync_registered(hub: Path) -> None:
    hub = hub.resolve()
    key = hashlib.sha256(str(hub).encode()).hexdigest()
    binding = Path.home() / ".local/share/startup/factory-bindings" / f"{key}.json"
    if not binding.exists():
        return
    try:
        config = json.loads(binding.read_text())
        root = Path(config["checkout"])
        port = config["port"]
        if (
            config["hub"] != str(hub)
            or not isinstance(port, int)
            or not 1 <= port <= 65535
        ):
            raise ValueError("Invalid local Factory binding")
        head = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
        ).strip()
        if head != REVISION:
            if head in UPGRADE_FROM:
                raise ValueError(UPGRADE_HINT)
            raise ValueError("The connected Hub version differs from this CLI's pin")
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "diff",
                "--quiet",
                "HEAD",
                "--",
                "scripts",
                "windmill_factory",
                "pilot",
                "requirements.txt",
            ],
            check=True,
        )
        options = ("--port", str(port))
        if config["local_checkouts"]:
            options += ("--local-checkouts",)
        sync_portfolio(hub, root, options)
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        subprocess.CalledProcessError,
    ) as exc:
        raise click.ClickException(
            f"Saved the portfolio entry, but Hub onboarding failed. Check the connected Hub and retry startup factory register. {exc}"
        ) from exc


def launch(hub: Path, *, upgrade: bool = False) -> None:
    try:
        root = checkout(hub=hub, upgrade=upgrade)
        env = compose_environment(root)
        binding = root / ".local/onboard-hub.json"
        binding.write_text(json.dumps(str(hub.resolve())))
        subprocess.run(
            [
                sys.executable,
                "scripts/start-compose.py",
                "--portfolio",
                str(hub.resolve()),
            ],
            cwd=root,
            env=env,
            check=True,
        )
        sync_portfolio(hub, root)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise click.ClickException(
            "Local Factory setup failed. Check Docker, GitHub access and the error above, then repeat onboarding."
        ) from exc
    click.echo(
        f"Factory ready: {LOCAL_URL}. Choose your model provider in the browser."
    )
    webbrowser.open(LOCAL_URL + "/?setup=model")
