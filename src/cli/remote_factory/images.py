"""Build only from a fresh checkout. No portfolio, credentials or Docker socket."""

import os
import subprocess
from pathlib import Path

from cli.factory_app import REPOSITORY, WINDMILL_DIST

# Independent lifecycle: advancing the local Compose pin must not invalidate
# status and open for a remote VM. No automatic remote migrations.
REVISION = "f89fb7b9fb2537bb61ae8fba3cf241e1a813ec3a"

UI = f"startup-remote-ui:{REVISION}"
ENGINE = f"startup-remote-windmill:{REVISION}"

# Start from the Hub's verified OSS runtime. The pilot has no Docker,
# personal agent sessions, npm credentials or external model providers.
WORKER = """
COPY --from=ghcr.io/astral-sh/uv:0.13.16 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git python3 argon2 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/factory
COPY requirements.txt ./
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv venv --python 3.12 /opt/factory/.venv && uv pip install --python /opt/factory/.venv/bin/python -r requirements.txt
COPY windmill_factory ./windmill_factory
COPY windmill ./windmill
COPY scripts/install-windmill-native.py scripts/git-askpass.py ./scripts/
COPY sprowi/experiment-metrics.mjs sprowi/measure-experiment.mjs ./sprowi/
ENV PATH=/opt/factory/.venv/bin:/usr/local/bin:/usr/bin:/bin FACTORY_DATA=/factory-data HOME=/factory-data/worker-home
"""


def build(directory: Path) -> Path:
    source = directory / "hub"

    def run(*args: str):
        subprocess.run(
            args, cwd=directory, check=True, capture_output=True, timeout=1200
        )

    if local := os.environ.get("STARTUP_FACTORY_HUB_SOURCE"):
        repo = str(Path(local).resolve())
    else:
        repo = "repository"
        run(
            "gh",
            "repo",
            "clone",
            REPOSITORY,
            repo,
            "--",
            "--no-checkout",
            "--filter=blob:none",
        )
    export_tree(directory, repo, REVISION)
    dockerfile = source / "Windmill.Dockerfile"
    with dockerfile.open("a") as f:
        f.write(WORKER)
    build_args = ("docker", "buildx", "build", "--platform", "linux/amd64", "--load")
    run(*build_args, "-t", UI, "hub")
    run(
        *build_args,
        "-f",
        "hub/Windmill.Dockerfile",
        "--build-arg",
        f"WINDMILL_DIST={WINDMILL_DIST}",
        "-t",
        ENGINE,
        "hub",
    )
    archive = directory / "hub.tar"
    run("docker", "save", "-o", str(archive), UI, ENGINE)
    run("gzip", "-1", str(archive))
    return directory / "hub.tar.gz"


def export_tree(directory: Path, repo: str, revision: str) -> None:
    source = directory / "hub"
    # Keep private host permissions on the enclosing temporary directory. The
    # non-root container user needs the tracked sources to be readable.
    archive = directory / "source.tar"
    subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            repo,
            "-c",
            "tar.umask=0022",
            "archive",
            "--format=tar",
            "-o",
            str(archive),
            revision,
        ],
        cwd=directory,
        check=True,
        capture_output=True,
        timeout=1200,
    )
    source.mkdir()
    subprocess.run(
        ["tar", "-xpf", str(archive), "-C", str(source)],
        check=True,
        capture_output=True,
        timeout=120,
    )
