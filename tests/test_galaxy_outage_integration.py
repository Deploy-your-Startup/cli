"""Run `startup ansible setup_ansible` with real Ansible and Git while Galaxy is down.

A local HTTP server stands in for Galaxy and local Git repositories for GitHub.
"""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "hetzner.hcloud": "6.12.0",
    "community.general": "13.4.0",
    "kubernetes.core": "6.5.0",
}


def git(*args, cwd):
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    subprocess.run(["git", *identity, *args], cwd=cwd, check=True, capture_output=True)


def repository(path, files, tag=None):
    path.mkdir(parents=True)
    for name, content in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(content)
    git("init", "-q", "-b", "main", cwd=path)
    git("add", "-A", cwd=path)
    git("commit", "-qm", "release", cwd=path)
    if tag:
        git("tag", "-a", tag, "-m", tag, cwd=path)


def publish(github, name, version, tag=None):
    """A collection that, like community.general, depends on another one."""
    namespace, short = name.split(".")
    metadata = {
        "namespace": namespace,
        "name": short,
        "version": version,
        "readme": "README.md",
        "authors": ["Test"],
        "dependencies": {"community.library_inventory_filtering_v1": ">=1.0.0"},
    }
    files = {"galaxy.yml": yaml.safe_dump(metadata), "README.md": "Test\n"}
    repository(github / f"{name}.git", files, tag or version)


@pytest.fixture
def galaxy():
    """Galaxy that answers every request with the given status."""
    servers = []

    def start(status):
        class API(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(status)

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), API)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def setup(tmp_path):
    """Run the public command for a project whose shared roles need `collections`."""
    github = tmp_path / "github"
    github.mkdir()

    def run(server, collections):
        roles = tmp_path / "deploy"
        if not roles.exists():
            document = yaml.safe_dump({"collections": collections})
            repository(roles, {"requirements.yml": document, "roles/a.yml": "---\n"})
        project = tmp_path / "deployment"
        project.mkdir(exist_ok=True)
        home = tmp_path / "ansible"
        command = [sys.executable, "-m", "cli.startup", "ansible", "setup_ansible"]
        result = subprocess.run(
            [
                *command,
                "--working-directory",
                str(project),
                "--repo-url",
                roles.as_uri(),
            ],
            env={
                **os.environ,
                "PYTHONPATH": str(ROOT / "src"),
                "UV_PROJECT_ENVIRONMENT": str(Path(sys.executable).parent.parent),
                "UV_NO_SYNC": "1",
                "ANSIBLE_HOME": str(home),
                "ANSIBLE_COLLECTIONS_PATH": str(home / "collections"),
                "ANSIBLE_GALAXY_SERVER": server,
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"url.{github.as_uri()}/.insteadOf",
                "GIT_CONFIG_VALUE_0": "https://github.com/ansible-collections/",
            },
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        manifests = (home / "collections").glob("ansible_collections/*/*/MANIFEST.json")
        infos = [json.loads(m.read_text())["collection_info"] for m in manifests]
        installed = {f"{i['namespace']}.{i['name']}": i["version"] for i in infos}
        return result, installed

    return github, run


def pins(versions):
    return [{"name": name, "version": version} for name, version in versions.items()]


@pytest.mark.parametrize("outage", ["server error", "no connection"])
def test_same_versions_come_from_github_while_galaxy_is_down(galaxy, setup, outage):
    # GIVEN Galaxy fails and GitHub has the pinned releases
    github, run = setup
    for name, version in PINS.items():
        publish(github, name, version)
    # Port 9 (discard) has no listener.
    server = galaxy(503) if outage == "server error" else "http://127.0.0.1:9"
    # WHEN the owner prepares Ansible
    result, installed = run(server, pins(PINS))
    # THEN the exact versions are installed and the output names the reason
    assert result.returncode == 0, result.stdout + result.stderr
    assert installed == PINS
    assert (
        "Ansible Galaxy is unavailable. Installing the same versions" in result.stdout
    )
    # AND a repeated run needs neither Galaxy nor GitHub
    github.rename(github.with_name("github-offline"))
    result, installed = run(server, pins(PINS))
    assert result.returncode == 0, result.stdout + result.stderr
    assert installed == PINS
    assert "Ansible Galaxy is unavailable" not in result.stdout


def test_an_answer_from_galaxy_is_no_outage(galaxy, setup):
    # GIVEN Galaxy answers that it does not know the collection, but GitHub has it
    github, run = setup
    publish(github, "hetzner.hcloud", "6.12.0")
    # WHEN the owner prepares Ansible THEN the original error stays and nothing is installed
    result, installed = run(galaxy(404), pins({"hetzner.hcloud": "6.12.0"}))
    assert result.returncode != 0
    assert "HTTP Code: 404" in result.stderr
    assert "GitHub" not in result.stdout + result.stderr
    assert installed == {}


@pytest.mark.parametrize(
    "extra, reported",
    [
        ({"name": "acme.tools", "version": "1.0.0"}, "acme.tools 1.0.0"),
        ({"name": "kubernetes.core", "version": ">=6.0.0"}, "kubernetes.core >=6.0.0"),
        (
            {"name": "kubernetes.core", "version": "6.5.0", "source": "https://a.test"},
            "kubernetes.core 6.5.0",
        ),
    ],
)
def test_no_partial_install_without_an_exact_official_source(
    galaxy, setup, extra, reported
):
    # GIVEN an outage and one collection the fallback cannot replace exactly
    github, run = setup
    publish(github, "hetzner.hcloud", "6.12.0")
    collections = [*pins({"hetzner.hcloud": "6.12.0"}), extra]
    # WHEN the owner prepares Ansible THEN the error names it and nothing is installed
    result, installed = run(galaxy(503), collections)
    assert result.returncode != 0
    assert f"no GitHub fallback for: {reported}." in result.stderr
    assert installed == {}


@pytest.mark.parametrize("published", ["6.11.0", "6.12.0 tag on 6.11.0"])
def test_missing_or_mislabeled_release_is_refused(galaxy, setup, published):
    # GIVEN GitHub lacks the pinned release, or its tag points to another version
    github, run = setup
    tag = "6.12.0" if "tag" in published else None
    publish(github, "hetzner.hcloud", "6.11.0", tag)
    # WHEN the owner prepares Ansible during an outage THEN no other version is used
    result, installed = run(galaxy(503), pins({"hetzner.hcloud": "6.12.0"}))
    assert result.returncode != 0
    expected = "contains hetzner.hcloud 6.11.0" if tag else "could not be downloaded"
    assert expected in result.stderr
    assert installed == {}
