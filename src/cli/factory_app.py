"""Start the pinned Startup Factory Hub."""

import hashlib
import ipaddress
import json
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

import click
import yaml

from cli.factory_instance import (
    instance_settings,
    local_sources,
    select_root,
    source_mounts,
)
from cli.factory_preview import start_preview

REPOSITORY = "Deploy-your-Startup/startup-factory-hub"
LEGACY_REPOSITORY = "Deploy-your-Startup/startup-factory"
REVISION = "1af5161d48638b6e87e88cc4e4a3a7d8d20979f5"
# Multi-arch OSS binary built from the Hub's pinned Windmill source.
WINDMILL_DIST = (
    "ghcr.io/deploy-your-startup/windmill-oss:1.910.0-cd733c1b1cb0ecd87cebf1f3085acd250817f96d"
    "@sha256:2c4be37b720b3c02b56255649224aaaff00ca7ebea12db6846f8908aaddda29f"
)
# Only Hub revisions pinned by these CLI releases can be upgraded in place.
UPGRADE_FROM = frozenset(
    {
        "ebd61042f79e8121a79cd649eca71d68eea1eec7",  # Hub v2026.12.28.1
        "400f9143fc0273bf4db3b3fff33560fd58f490a1",  # Hub v2026.12.27.2
        "4dc040ebba9b27efee89eb2d3645bede0a6b107d",  # Hub v2026.12.27.1
        "d0fb8460fc9bebc8c0a4c2838cdd7b08f2f42736",  # Hub v2026.12.25.3
        "75d1be734d28e082adf789a4aabd16f4b8fc9bb5",  # Hub v2026.12.25.2
        "46f9e0e73ec7b86d910775d244cf26261eba6dcc",  # Hub v2026.12.25.1
        "ea7b063c2b801c1fbc572da849a1d629e184cce8",  # Hub v2026.12.23.2
        "4407192ba9c644359eecb763cb7d04a2cbaa3d07",  # Hub v2026.12.23.1
        "f7c7bffbf8861803b17d1d9ca7eb987072c2b222",  # Hub v2026.12.22.8
        "6e4b61c21a4a4f12699d00a880b93e05619bafc4",  # Hub v2026.12.22.7
        "fc11943a97245eb3275e5a6ca0ad4f4455639e20",  # Hub v2026.12.22.6
        "8c63cc5c056bd70c70634cc7cf4e5ae790418218",  # Hub v2026.12.22.5
        "8de836a7bdc479bfce7f702264c3c3e284b1b104",  # Hub v2026.12.22.4
        "6bf4d7df9957698abb9ac387fa86d8b8268f7d7f",  # Hub v2026.12.22.3
        "5d9f0a447a20fea2879cabd1fe9fe2b25e3fc61d",  # Hub v2026.12.22.2
        "824adbfa3f57d514d7cf5145cfd9f40369a25a1e",  # Hub v2026.12.21.20
        "02f7d7a0676d8dc151446f09ded020b1e951d49f",  # Hub v2026.12.21.18
        "60785be2a4413717e9327c8054a13f3110d4ca6e",  # Hub v2026.12.21.17
        "a5436479eb657aef788bbbd7cebfa7138925fe93",  # Hub v2026.12.21.14
        "5e36fd0216db3e4069f4ee5587d375384c0e2f21",  # Hub v2026.12.21.13
        "94417ffbb788288cb8b23c62662d0ed145e8d022",  # Hub v2026.12.21.12
        "603528ca8cde22d90bf2eb149094537654157571",  # Hub v2026.12.21.10
        "f89fb7b9fb2537bb61ae8fba3cf241e1a813ec3a",  # Hub v2026.12.21.9
        "aae7d2de540559a7c0448e26bfe661d3d4eb4cc1",  # Hub v2026.12.21.8
        "25c77305c94c4102e644d09973226a225d9cb94e",  # Hub v2026.12.21.7
        "655f9bfd419b3f4e62e0b5d373f7159a240e0cd0",  # Hub v2026.12.21.6
        "efe85cbc96290f0a7cfff778e4e32b1dad4f5451",  # Hub v2026.12.21.5
        "c9f34c484f3531114c1577410826f08b6318caf9",  # Hub v2026.12.21.4
        "d19ede1001612f92b9ae6bdf689bf1d40ea724f2",  # Hub v2026.12.21.3
        "9d82485121737fc67febcbdd66ac12d82a6b5264",  # Hub v2026.12.21.2
        "27207493321daa09b4a7021dc13b1873488b91f3",  # Hub v2026.12.21.1
        "37486836bd69213470aef343556c84008e939106",  # Hub v2026.12.18.9
        "eb6442b3a32769f9cd4618268e1a33f4a61b0f95",  # Hub v2026.12.18.8
        "020a8f8502582a59cb84808d2fbfb8139dc67999",  # Hub v2026.12.18.7
        "6ff6ad2bdf75ae17daf32130c7c4e2293ff31e6e",  # Hub v2026.12.18.6
        "4ed4b5a2160c2cec7756668b3c39ce757f8f2084",  # Hub v2026.12.18.5
        "411ae58601f065b80e157fe45cb458275385e4a2",  # Hub v2026.12.18.4
        "c0060fcf03b70b45ad699d2199ae77fcc1c267d5",  # Hub v2026.12.18.3
        "83794a7cce7bbc77917f4af589282f6b00b59c76",  # Hub v2026.12.18.2
        "87aad39ef1392f0de2a3a54f6d745daabf7825bf",  # Hub v2026.12.18.1
        "d774e14852c47572c9299858553474475b606cb7",  # v0.1.80
        "f6aaa5a9dc35858915921b998c31b40ab4938395",  # v0.1.79
        "f4292c306d034bb600c253c4a4657147e125a179",  # v0.1.76 to v0.1.78
        "93a0171b74ec54ba813262185edae3bdb3ae8bae",  # v0.1.75
        "61f58dc14e28b4704106f1a3c951c091d66a0abe",  # v0.1.74
        "6cd439eb8add2cd09708b93ec491da6cab7dcab1",  # v0.1.73
        "fc1b6c6177076a40a40db5d95aee50e0d7bb0f73",  # v0.1.72
        "c57ffcaf854643e471c4ad26358c18273aba48bb",  # Hub v2026.12.16.8
        "1d362f84ce4f7b5f1fdf00c872b373006ddc5889",  # v0.1.71
        "474eb7e562d3751d4b7a4dfcae0696f88b88183f",  # signed OSS gates
        "4875ffe6aeef2e2d102822f186985ceb5605a6ac",  # English Hub
        "69a7aead877ec81c43f86ce484ac2db88c24e6ab",  # v0.1.69
        "794f84427976ef6baf93c11478b37391bee1596c",  # v0.1.67 and v0.1.68
        "923c62daded4facabc944b09aeb745ec6444e7ef",  # Hub v2026.12.16.2
        "d4db51526170a2928513f4f7e743422affd944a1",  # v0.1.65
        "4ad95de327f1506a18bd1c229a774967b1a9562b",  # v0.1.63
        "9b36660bd04111f2ed3cb51a1c1b7d12002dbf4c",  # v0.1.64
    }
)
UPGRADE_HINT = (
    "Run startup factory onboard --upgrade-hub from your existing Factory folder "
    "to upgrade the local Hub and keep its data."
)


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
    root = select_root(hub, root, upgrade=upgrade)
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


def compose_environment(
    root: Path, local_hub: Path | None
) -> tuple[dict[str, str], int]:
    local = root / ".local"
    local.mkdir(mode=0o700, exist_ok=True)
    project, port = instance_settings(root)
    config = local / "onboard-compose.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "services": {
                    "windmill": {"build": {"args": {"WINDMILL_DIST": WINDMILL_DIST}}},
                    **(source_mounts(local_hub) if local_hub else {}),
                    "ui": {
                        "user": f"{os.getuid()}:{os.getgid()}",
                        "environment": {
                            "FACTORY_LOCAL_UI_KEY_FILE": "/run/factory-ui-key",
                            "PORT": str(port),
                        },
                        "volumes": [
                            "./.local/compose/native-ui-token:/run/factory-ui-key:ro"
                        ],
                    },
                }
            },
            sort_keys=False,
        )
    )
    if port != 8787:
        # The local access proxy checks the browser Host against its own PORT.
        # Override both ends, never inherit the primary installation's mounts.
        with config.open("a") as stream:
            stream.write(f'    ports: !override ["127.0.0.1:{port}:{port}"]\n')
        subnet_file = local / "network-subnet"
        if subnet_file.exists():
            subnet = ipaddress.IPv4Network(subnet_file.read_text().strip())
            with config.open("a") as stream:
                stream.write(
                    f"networks:\n  default:\n    ipam:\n      config:\n        - subnet: {subnet}\n"
                )
        base = root / "compose.yaml"
        return dict(
            os.environ,
            COMPOSE_PROJECT_NAME=project,
            COMPOSE_FILE=str(base) + os.pathsep + str(config),
            WM_BASE_URL=f"http://127.0.0.1:{port}",
        ), port
    files = [
        path
        for path in compose_label("config_files").split(",")
        if path and Path(path) != config
    ]
    base = os.pathsep.join(files) or "compose.yaml"
    return dict(
        os.environ,
        COMPOSE_PROJECT_NAME=project,
        COMPOSE_FILE=base + os.pathsep + str(config),
    ), port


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


def start_stack(root, hub, env, port, local):
    """Retry only an isolated Compose network allocation failure."""
    command = [
        sys.executable,
        "scripts/start-compose.py",
        "--portfolio",
        str(hub.resolve()),
    ]
    subnet = root / ".local/network-subnet"
    if port == 8787 or subnet.exists():
        subprocess.run(command, cwd=root, env=env, check=True)
        return
    exhausted = False
    with subprocess.Popen(
        command, cwd=root, env=env, stderr=subprocess.PIPE, text=True, errors="replace"
    ) as process:
        assert process.stderr is not None
        for line in process.stderr:
            sys.stderr.write(line)
            if "all predefined address pools have been fully subnetted" in line.lower():
                exhausted = True
        status = process.wait()
    if not status:
        return
    if not exhausted:
        raise subprocess.CalledProcessError(status, command)
    # Docker still rejects overlaps. Never delete networks or change daemon settings.
    key = hashlib.sha256(str(hub.resolve()).encode()).digest()
    network = f"10.{200 + key[0] % 50}.{key[1]}.{(key[2] % 8) * 32}/27"
    click.echo(f"Docker address pools full. Retrying this Factory on {network}.")
    with subnet.open("x") as stream:
        stream.write(network)
    env, _ = compose_environment(root, hub if local else None)
    subprocess.run(command, cwd=root, env=env, check=True)


def launch(hub: Path, *, upgrade: bool = False, artifacts: dict | None = None) -> str:
    try:
        root = checkout(hub=hub, upgrade=upgrade)
        (root / ".local").mkdir(mode=0o700, exist_ok=True)
        local = local_sources(root, hub)
        env, port = compose_environment(root, hub if local else None)
        binding = root / ".local/onboard-hub.json"
        binding.write_text(json.dumps(str(hub.resolve())))
        start_stack(root, hub, env, port, local)
        start_preview(root, env)
        options = ("--port", str(port))
        if artifacts:
            options += ("--artifact-storage", json.dumps(artifacts))
        if local:
            options += ("--local-checkouts",)
            click.echo(
                "Workers read local startup checkouts. GitHub publishing requires separate authorization."
            )
        sync_portfolio(hub, root, options)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise click.ClickException(
            "Local Factory setup failed. Check Docker, GitHub access and the error above, then repeat onboarding."
        ) from exc
    url = f"http://127.0.0.1:{port}"
    click.echo(f"Factory ready: {url}. Choose your model provider in the browser.")
    webbrowser.open(url + "/?setup=model")
    return url
