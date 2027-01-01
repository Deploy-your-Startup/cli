"""Real CLI, Copier and Git lifecycle; no account or infrastructure mutations."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, text=True, capture_output=True, check=True
    )


def cli(root, *args, answers="", env=None):
    return subprocess.run(
        [sys.executable, "-m", "cli.startup", *args],
        cwd=root,
        input=answers,
        text=True,
        capture_output=True,
        check=False,
        timeout=40,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT / "src"),
            "NO_COLOR": "1",
            **(env or {}),
        },
    )


@pytest.fixture(autouse=True)
def isolated_factory_state(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "state-home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "state-config"))


@pytest.fixture
def workspace(tmp_path):
    # GIVEN a real versioned Copier source with the Factory contract.
    source = tmp_path / "source"
    source.mkdir()
    (source / "copier.yml").write_text("project_name: my-factory\n")
    (source / ".startup-factory.yml").write_text("schema: 1\n")
    (source / "projects.yaml").write_text(
        "# Owner registry\nprojects: []\n\n# Shared tools\ntooling: []\n"
    )
    (source / ".copier-answers.yml.jinja").write_text(
        "{{ _copier_answers | to_nice_yaml }}\n"
    )
    (source / "README.md.jinja").write_text("# {{ project_name }}\n")
    git(source, "init", "-b", "main")
    git(
        source,
        "-c",
        "user.name=Factory tests",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "add",
        "-A",
    )
    git(
        source,
        "-c",
        "user.name=Factory tests",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "template",
    )
    git(source, "-c", "tag.gpgsign=false", "tag", "v1.0.0")
    destination = tmp_path / "owner's factory"
    return source, destination


def initialize(workspace, *options, env=None, answers=""):
    source, destination = workspace
    return cli(
        source.parent,
        "factory",
        "init",
        "--template",
        str(source),
        "--version",
        "v1.0.0",
        "--project-dir",
        str(destination),
        *options,
        answers=answers,
        env=env,
    )


def project_in(
    destination,
    name="example-app",
    repo="https://github.com/example-owner/example-app.git",
):
    project = destination / "projects/startups" / name
    project.mkdir(parents=True)
    git(project, "init", "-b", "main")
    git(project, "remote", "add", "origin", repo)
    return project


def test_creation_and_resume_preserve_owner_files(workspace):
    # WHEN the real CLI creates a Factory and the owner adds data before resuming.
    first = initialize(workspace)
    assert first.returncode == 0, first.stdout + first.stderr
    _source, destination = workspace
    registry = destination / "projects.yaml"
    registry.write_text("# Personal comment\nprojects: []\ntooling: []\n")
    (destination / "private-notes.md").write_text("owner notes")
    before = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()}
    second = initialize(workspace)
    # THEN no owner files or the versioned baseline are rewritten.
    assert second.returncode == 0, second.stderr
    assert {
        p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()
    } == before
    assert (
        yaml.safe_load((destination / ".copier-answers.yml").read_text())["_commit"]
        == "v1.0.0"
    )
    assert "Manage discovery and feature runs in Factory Hub." in second.stdout
    assert str(destination / "projects/startups") not in first.stderr


def test_setup_without_kubectl_prepares_workspace_without_installing_it(
    workspace, tmp_path
):
    # GIVEN every required Factory tool except kubectl, and Homebrew available.
    binaries = tmp_path / "bin"
    binaries.mkdir()
    calls = tmp_path / "calls"
    for tool in ("mise", "uv", "yq", "gh", "brew"):
        (binaries / tool).write_text(
            f'#!/bin/sh\nprintf \'{tool} %s\\n\' "$*" >> "{calls}"\n'
        )
        (binaries / tool).chmod(0o755)
    # Mirror the system tools without kubectl; CI runners preinstall it.
    system = tmp_path / "system"
    system.mkdir()
    # Reproduce merged /usr layouts with the same dangling command in both
    # directories, even on hosts whose system directories have no broken links.
    system_tools = tmp_path / "system-tools"
    system_tools.mkdir()
    (system_tools / "missing-command").symlink_to(system_tools / "missing-target")
    for directory in (system_tools, system_tools, Path("/usr/bin"), Path("/bin")):
        for tool in directory.iterdir():
            target = system / tool.name
            if tool.name != "kubectl" and not os.path.lexists(target):
                target.symlink_to(tool)
    assert (system / "missing-command").readlink() == system_tools / "missing-command"
    path = os.pathsep.join((str(binaries), str(system)))
    assert shutil.which("kubectl", path=path) is None
    # WHEN the real CLI creates the Factory with setup.
    result = initialize(workspace, "--setup", env={"PATH": path})
    # THEN setup completes, runs the workspace init and never installs kubectl.
    assert result.returncode == 0, result.stdout + result.stderr
    recorded = calls.read_text()
    assert "mise exec -- ./scripts/init.sh" in recorded
    assert "brew" not in recorded
    assert "Missing Factory tools" not in result.stdout + result.stderr


@pytest.mark.parametrize("kind", ["nonempty", "symlink", "foreign-template"])
def test_refuses_unrelated_destinations(workspace, kind):
    # GIVEN an owner folder that must not be adopted or overwritten.
    _source, destination = workspace
    destination.mkdir()
    (destination / "notes").write_text("keep")
    if kind == "symlink":
        original = destination.with_name("original")
        destination.rename(original)
        destination.symlink_to(original)
    if kind == "foreign-template":
        (destination / ".startup-factory.yml").write_text("schema: 1\n")
        (destination / ".copier-answers.yml").write_text("_src_path: another-source\n")
    # WHEN initializing, THEN fail without modifying existing notes.
    result = initialize(workspace)
    assert result.returncode != 0
    assert (destination / "notes").read_text() == "keep"


@pytest.mark.parametrize(
    "registry",
    [
        "# Owner comment\nprojects: [] # portfolio\n\n# Tools comment\ntooling: []\n",
        "# Owner comment\nprojects:\n  - name: original\n    repo: git@github.com:example-owner/original.git\n    deployed: true\n    url: original.example.com\n\n# Tools comment\ntooling: []\n",
        "projects: [{name: original, repo: 'https://github.com/example-owner/original.git'}]\ntooling: []\n",
    ],
)
def test_register_is_idempotent_and_preserves_owner_data(workspace, registry):
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    path = destination / "projects.yaml"
    path.write_text(registry)
    original = yaml.safe_load(registry)
    project = project_in(destination)
    # WHEN registering a real startup repository twice.
    first = cli(destination, "factory", "register", str(project))
    registered = path.read_text()
    second = cli(destination, "factory", "register", str(project))
    # THEN only name/actual remote are added, no live state is invented.
    assert first.returncode == second.returncode == 0, first.stderr + second.stderr
    assert path.read_text() == registered
    data = yaml.safe_load(registered)
    assert data["projects"] == [
        *original["projects"],
        {
            "name": "example-app",
            "repo": "https://github.com/example-owner/example-app.git",
        },
    ]
    for comment in ("# Owner comment", "# Tools comment"):
        if comment in registry:
            assert comment in registered


def test_conflicting_registry_blocks_bootstrap_before_resources(workspace):
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    path = destination / "projects.yaml"
    before = "projects: [{name: example-app, repo: 'https://github.com/other-owner/example-app.git'}]\ntooling: []\n"
    path.write_text(before)
    # WHEN bootstrapping the same name for a different account.
    result = cli(
        destination,
        "bootstrap",
        "--yes",
        "--kind",
        "pitch",
        "--project-name",
        "example-app",
        "--base-domain",
        "example.com",
        "--github-username",
        "example-owner",
    )
    # THEN the real CLI stops before any provider step and preserves the registry.
    assert result.returncode != 0
    assert "another repository" in result.stderr
    assert path.read_text() == before
    assert not (destination / "projects").exists()


def test_bootstrap_uses_factory_folder_and_cancellation_writes_nothing(workspace):
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    # WHEN reviewing the real bootstrap plan in a Factory and cancelling.
    result = cli(
        destination,
        "bootstrap",
        "--kind",
        "pitch",
        "--project-name",
        "example-app",
        "--base-domain",
        "example.com",
        "--github-username",
        "example-owner",
        answers="n\n",
    )
    # THEN there is no redundant folder question, and no project is created.
    assert result.returncode == 0, result.stderr
    assert str(destination / "projects/startups/example-app") in result.stdout
    assert "Project folder" not in result.stdout
    assert "Cancelled" in result.stdout
    assert not (destination / "projects").exists()


@pytest.mark.parametrize(
    "invalid",
    [
        "projects: [\n",
        "projects: wrong\n",
        "projects: [{name: duplicate, repo: a}, {name: duplicate, repo: b}]\n",
    ],
)
def test_invalid_registry_stops_with_actionable_error(workspace, invalid):
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    path = destination / "projects.yaml"
    path.write_text(invalid)
    result = cli(destination, "factory", "register", str(project_in(destination)))
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert path.read_text() == invalid


def test_registration_rejects_credential_bearing_remote(workspace):
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    project = project_in(
        destination,
        repo="https://synthetic-token@github.com/example-owner/example-app.git",
    )
    # WHEN a remote contains credentials, THEN none enter the registry or diagnostics.
    result = cli(destination, "factory", "register", str(project))
    assert result.returncode != 0
    assert (
        "synthetic-token"
        not in result.stdout
        + result.stderr
        + (destination / "projects.yaml").read_text()
    )


@pytest.mark.parametrize("fail_secret", [False, True])
def test_real_bootstrap_registers_created_repository_even_after_failure(
    workspace, monkeypatch, fail_secret
):
    import httpx
    from click.testing import CliRunner

    from cli.startup import cli as entrypoint

    assert initialize(workspace).returncode == 0
    source, destination = workspace
    # GIVEN a real pitch template, bare GitHub repository and provider boundaries.
    pitch = source.parent / "pitch"
    pitch.mkdir()
    (pitch / "copier.yml").write_text(
        "project_name: example-app\nbase_domain: app.example.com\ngithub_username: example-owner\n"
    )
    (pitch / ".copier-answers.yml.jinja").write_text(
        "{{ _copier_answers | to_nice_yaml }}\n"
    )
    (pitch / "README.md.jinja").write_text("# {{ project_name }}\n")
    git(pitch, "init", "-b", "main")
    git(pitch, "add", "-A")
    git(
        pitch,
        "-c",
        "user.name=Factory tests",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "pitch",
    )
    remote = source.parent / "github.git"
    git(source.parent, "init", "--bare", str(remote))
    binaries = source.parent / "bin"
    binaries.mkdir()
    gh = binaries / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        + """import os, subprocess, sys
args = sys.argv[1:]
if args[:2] == ['auth', 'status']: print("- Token scopes: 'repo', 'read:packages'"); sys.exit(0)
if args and args[0] == 'api': print('X-OAuth-Scopes: repo, read:packages'); sys.exit(0)
if args[:2] == ['repo', 'view'] and '--json' in args: print('PRIVATE'); sys.exit(0)
if args[:2] == ['repo', 'view']: sys.exit(0 if 'deploy-your-startup' in args[2] or os.environ.get('CREATED_REPO') else 1)
if args[:2] == ['repo', 'create']:
    subprocess.run(['git', 'remote', 'add', 'origin', 'https://github.com/example-owner/example-app.git'], check=True)
    sys.exit(0)
if args[:2] == ['secret', 'set']: sys.exit(17 if os.environ.get('FAIL_SECRET') else 0)
sys.exit(99)
"""
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", str(binaries) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    config = {
        "user.name": "Factory tests",
        "user.email": "test@example.invalid",
        "commit.gpgsign": "false",
        f"url.{remote}.insteadOf": "https://github.com/example-owner/example-app.git",
    }
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(len(config)))
    for i, (key, value) in enumerate(config.items()):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{i}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{i}", value)
    if fail_secret:
        monkeypatch.setenv("FAIL_SECRET", "1")
    calls = []

    def cloudflare_get(url, **kwargs):
        calls.append(url)
        if url.endswith("/user/tokens/verify"):
            result = {}
        elif url.endswith("/accounts"):
            result = [{"id": "local-account"}]
        elif url.endswith("/zones"):
            result = [
                {
                    "id": "zone",
                    "name": "example.com",
                    "name_servers": [],
                    "status": "active",
                }
            ]
        elif "/dns_records" in url:
            result = []
        elif "/domains/" in url:
            result = {"status": "active"}
        elif "/pages/projects/" in url:
            result = {"subdomain": "example-app.pages.dev"}
        else:
            raise AssertionError(f"Unexpected provider GET {url}")
        return httpx.Response(200, json={"success": True, "result": result})

    def cloudflare_post(url, **kwargs):
        assert "/domains" in url or "/dns_records" in url
        calls.append(url)
        return httpx.Response(200, json={"success": True, "result": {}})

    monkeypatch.setattr(httpx, "get", cloudflare_get)
    monkeypatch.setattr(httpx, "post", cloudflare_post)
    monkeypatch.chdir(destination)
    options = [
        "bootstrap",
        "--yes",
        "--kind",
        "pitch",
        "--project-name",
        "example-app",
        "--base-domain",
        "app.example.com",
        "--github-username",
        "example-owner",
        "--template",
        str(pitch),
        "--template-version",
        "HEAD",
        "--cloudflare-token",
        "synthetic-token",
        "--cloudflare-account-id",
        "local-account",
    ]
    # WHEN the actual bootstrap creates the repository and finishes or fails later.
    first = CliRunner().invoke(entrypoint, options)
    assert first.exit_code == (1 if fail_secret else 0), first.output
    # THEN the real registry records only the actual remote, even on interruption.
    registry = (destination / "projects.yaml").read_text()
    assert yaml.safe_load(registry)["projects"] == [
        {
            "name": "example-app",
            "repo": "https://github.com/example-owner/example-app.git",
        }
    ]
    assert "Registered example-app" in first.output
    if fail_secret:
        assert "Could not set the GitHub secret CLOUDFLARE_API_TOKEN" in first.output
        monkeypatch.delenv("FAIL_SECRET")
    # WHEN resuming, THEN project edits survive and the registry does not grow.
    (destination / "projects/startups/example-app/README.md").write_text(
        "Owner customization\n"
    )
    second = CliRunner().invoke(entrypoint, options)
    assert second.exit_code == 0, second.output
    assert (destination / "projects.yaml").read_text() == registry
    assert (
        destination / "projects/startups/example-app/README.md"
    ).read_text() == "Owner customization\n"
    assert calls


def test_onboarding_offers_a_free_folder_when_the_default_is_taken(workspace, tmp_path):
    source, _ = workspace
    # GIVEN an unrelated workspace already occupies the default Factory folder.
    home = tmp_path / "home"
    occupied = home / "Projects/startup-factory"
    occupied.mkdir(parents=True)
    (occupied / "notes").write_text("keep")
    # WHEN onboarding, first choosing the occupied folder, then the suggestion.
    result = cli(
        tmp_path,
        "factory",
        "onboard",
        "--template",
        str(source),
        "--version",
        "v1.0.0",
        answers=f"{occupied}\n\n",
        # System tools only: no Homebrew or workspace tools for setup.
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
    )
    # THEN the user is asked again, but missing tools prevent creating the Factory.
    output = result.stdout + result.stderr
    suggestion = home / "Projects/startup-factory-2"
    assert f"[{suggestion}]" in output
    assert "Choose another folder" in output
    assert not suggestion.exists()
    assert (occupied / "notes").read_text() == "keep"
    assert sorted(p.name for p in occupied.iterdir()) == ["notes"]
    # The guided flow continues itself, so it prints no manual next steps.
    assert "Next: cd" not in output
    # Without workspace tools, setup stops with an actionable message.
    assert result.returncode != 0
    assert "existing Factory files are preserved" in result.stderr


@pytest.mark.parametrize("command", ["init", "onboard"])
@pytest.mark.parametrize("existing", [False, True])
def test_missing_tools_stop_before_factory_creation(workspace, command, existing):
    # GIVEN a machine without Homebrew and Factory workspace tools.
    source, destination = workspace
    before = {}
    if existing:
        assert initialize(workspace).returncode == 0
        (destination / "owner-notes").write_text("keep")
        before = {p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()}
    # WHEN starting setup through either public Factory entrypoint.
    result = cli(
        source.parent,
        "factory",
        command,
        "--template",
        str(source),
        "--version",
        "v1.0.0",
        "--project-dir",
        str(destination),
        *(["--setup"] if command == "init" else []),
        env={"PATH": str(source.parent / "no-tools")},
    )
    # THEN the user sees all missing tools before any Factory files are written.
    assert result.returncode == 1
    assert "Missing Factory tools: mise, uv, yq, gh" in result.stderr
    assert "brew install mise uv yq gh" in result.stderr
    if existing:
        assert {
            p.name: p.read_bytes() for p in destination.iterdir() if p.is_file()
        } == before
    else:
        assert not destination.exists()
    assert "Factory created" not in result.stdout


def progress(tmp_path):
    import json

    paths = list(tmp_path.rglob("state.json"))
    assert len(paths) == 1
    return paths[0], json.loads(paths[0].read_text())


def test_factory_failure_before_folder_creation_is_discoverable(workspace, tmp_path):
    # GIVEN missing setup prerequisites, WHEN creation fails before rendering.
    source, destination = workspace
    result = initialize(workspace, "--setup", env={"PATH": "/usr/bin:/bin"})
    assert result.returncode != 0
    assert not destination.exists()
    # THEN a separate process recovers the exact folder, failed step and next command.
    status = cli(tmp_path, "factory", "status")
    assert status.returncode == 0, status.stderr
    assert str(destination) in status.stdout
    assert "Current step: prerequisites" in status.stdout
    assert "Destination folder does not exist" in status.stdout
    assert "startup factory init --resume" in result.stderr
    _, saved = progress(tmp_path)
    assert saved["source"] == str(source)
    assert saved["setup_requested"] is True
    assert saved["workflow_failure"] == "ClickException"


def test_failed_setup_resumes_saved_folder_and_preserves_owner_files(
    workspace, tmp_path
):
    # GIVEN installed tools whose runtime installation fails at the external mise boundary.
    tools = tmp_path / "tools"
    tools.mkdir()
    calls = tmp_path / "calls"
    broken = tmp_path / "fail-install"
    broken.touch()
    for name in ("uv", "yq", "gh"):
        tool = tools / name
        tool.write_text("#!/bin/sh\nexit 0\n")
        tool.chmod(0o755)
    mise = tools / "mise"
    mise.write_text(
        f'#!/bin/sh\necho "$*" >> "{calls}"\nif [ "$1" = install ] && [ -f "{broken}" ]; then echo synthetic-private-error >&2; exit 17; fi\n'
    )
    mise.chmod(0o755)
    environment = {"PATH": str(tools) + os.pathsep + os.environ["PATH"]}
    first = initialize(workspace, "--setup", env=environment)
    assert first.returncode != 0
    _, destination = workspace
    (destination / "README.md").write_text("owner changes")
    _, saved = progress(tmp_path)
    assert saved["workflow_step"] == "runtimes"
    assert saved["workflow_last_completed"] == "trust"
    assert "synthetic-private-error" not in str(saved)
    # WHEN another CLI process resumes without the original folder or options.
    broken.unlink()
    second = cli(tmp_path, "factory", "init", "--resume", env=environment)
    # THEN the saved setup completes and owner data survives; prerequisites are rechecked.
    assert second.returncode == 0, second.stdout + second.stderr
    assert (destination / "README.md").read_text() == "owner changes"
    assert "exec -- ./scripts/init.sh" in calls.read_text()
    _, saved = progress(tmp_path)
    assert saved["workflow_step"] == "complete"
    assert saved["workflow_failure"] is None
    assert calls.read_text().count("trust ") == 2


def test_resume_publication_uses_snapshot_without_source(workspace, tmp_path):
    import json

    # GIVEN a saved publication checkpoint after some files reached the destination.
    assert initialize(workspace).returncode == 0
    source, destination = workspace
    path, saved = progress(tmp_path)
    saved.update(step="publish", last_completed="render")
    path.write_text(json.dumps(saved))
    (destination / "README.md").unlink()
    source.rename(source.with_name("source-unavailable"))
    # WHEN resuming in another process, THEN missing files come from the verified snapshot.
    result = cli(tmp_path, "factory", "init", "--resume")
    assert result.returncode == 0, result.stderr
    assert (destination / "README.md").read_text() == f"# {destination.name}\n"
    assert progress(tmp_path)[1]["step"] == "complete"


def test_resume_publication_preserves_conflicting_file(workspace, tmp_path):
    import json

    # GIVEN an interrupted publication and a conflicting owner edit.
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    path, saved = progress(tmp_path)
    saved["step"] = "publish"
    path.write_text(json.dumps(saved))
    (destination / "README.md").write_text("owner edit")
    # WHEN resumed, THEN it stops without overwriting or marking publication complete.
    result = cli(tmp_path, "factory", "init", "--resume")
    assert result.returncode != 0
    assert "Existing file differs; preserved" in result.stderr
    assert (destination / "README.md").read_text() == "owner edit"
    assert progress(tmp_path)[1]["step"] == "publish"


def test_resume_rejects_conflicting_plan_and_status_reads_actual_files(
    workspace, tmp_path
):
    # GIVEN a saved Factory, WHEN resuming with another version, THEN reject the changed plan.
    assert initialize(workspace).returncode == 0
    _, destination = workspace
    result = cli(tmp_path, "factory", "init", "--resume", "--version", "v999")
    assert result.returncode != 0
    assert "differ from the saved" in result.stderr
    # WHEN an owner changes a generated file, THEN status reports disk state.
    (destination / "README.md").write_text("owner changes")
    status = cli(tmp_path, "factory", "status", "--project-dir", str(destination))
    assert status.returncode == 0, status.stderr
    assert "Generated file changed: README.md" in status.stdout


def test_credential_urls_are_rejected_before_saving_or_printing(workspace, tmp_path):
    # GIVEN a URL containing a credential, WHEN starting, THEN it never enters progress or output.
    result = cli(
        tmp_path,
        "factory",
        "init",
        "--template",
        "https://user:synthetic-secret@example.invalid/template",
    )
    assert result.returncode != 0
    assert "credential-free" in result.stderr
    assert "synthetic-secret" not in result.stdout + result.stderr
    assert not list(tmp_path.rglob("state.json"))


def test_resume_without_state_is_actionable(tmp_path):
    # GIVEN no saved state, WHEN resuming, THEN fail without creating a new Factory.
    result = cli(tmp_path, "factory", "init", "--resume")
    assert result.returncode != 0
    assert "No saved Factory setup" in result.stderr
    assert not list(tmp_path.rglob("state.json"))


FAKE_GH = """import json, os, subprocess, sys
args = sys.argv[1:]
with open(os.environ['GH_CALLS'], 'a') as calls:
    calls.write(json.dumps(args) + '\\n')
login = os.environ.get('GH_LOGIN', '')
if args[:1] == ['api'] and 'user' in args:
    if not login: sys.exit(1)
    print('42\\t' + login if '@tsv' in args[-1] else login); sys.exit(0)
if args[:2] == ['repo', 'view']:
    if os.environ.get('GH_PRIVATE_REPO') == args[2]: print('{"visibility": "PRIVATE"}'); sys.exit(0)
    if os.environ.get('GH_EXISTING'): print('{"visibility": "PUBLIC"}'); sys.exit(0)
    sys.exit(1)
if args[:2] == ['repo', 'create']:
    source = args[args.index('--source') + 1]
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', os.environ['GH_REMOTE']], check=True)
    subprocess.run(['git', '-C', source, 'remote', 'add', 'origin', os.environ['GH_REMOTE']], check=True)
    subprocess.run(['git', '-C', source, 'push', '-q', '-u', 'origin', 'HEAD'], check=True)
    sys.exit(0)
sys.exit(99)
"""


@pytest.fixture
def github(tmp_path):
    """A gh stand-in whose created repository is a real bare Git remote."""
    binaries = tmp_path / "gh-bin"
    binaries.mkdir()
    gh = binaries / "gh"
    gh.write_text(f"#!{sys.executable}\n" + FAKE_GH)
    gh.chmod(0o755)
    calls = tmp_path / "gh-calls"
    calls.touch()
    environment = {
        "PATH": str(binaries) + os.pathsep + os.environ["PATH"],
        "GH_CALLS": str(calls),
        "GH_LOGIN": "example-owner",
        "GH_REMOTE": str(tmp_path / "github-remote.git"),
        # No global Git identity, like a new Mac.
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }

    def recorded():
        import json

        return [json.loads(line) for line in calls.read_text().splitlines()]

    return environment, recorded, tmp_path / "github-remote.git"


def log(root, *args):
    return git(root, "log", "--format=%an <%ae>|%s", *args).stdout.splitlines()


@pytest.mark.parametrize("compatible", [True, False])
def test_onboard_checks_existing_private_repository_before_rendering(
    workspace, github, compatible
):
    # GIVEN GitHub already holds a private repository for this folder name.
    source, old_checkout = workspace
    env, recorded, remote = github
    assert initialize(workspace, "--github", env=env, answers="\n").returncode == 0
    registry = (
        "projects: [{name: demo, repo: 'https://github.com/example-owner/demo.git'}]\n"
    )
    (old_checkout / "projects.yaml").write_text(registry)
    if not compatible:
        (old_checkout / ".startup-factory.yml").unlink()
    git(old_checkout, "-c", "commit.gpgsign=false", "commit", "-am", "Owner registry")
    git(old_checkout, "push")
    calls_before_onboarding = len(recorded())

    tools = Path(env["PATH"].split(os.pathsep)[0])
    for name in ("mise", "uv", "yq", "kubectl"):
        tool = tools / name
        tool.write_text("#!/bin/sh\nexit 0\n")
        tool.chmod(0o755)
    destination = source.parent / "startup-factory"
    owner_repo = "example-owner/startup-factory"
    remote_url = f"https://github.com/{owner_repo}.git"
    env.update(
        GH_PRIVATE_REPO=owner_repo,
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0=f"url.{remote}.insteadOf",
        GIT_CONFIG_VALUE_0=remote_url,
    )

    # WHEN the owner starts onboarding in a fresh folder and accepts the checkout.
    result = cli(
        source.parent,
        "factory",
        "onboard",
        "--project-dir",
        str(destination),
        "--template",
        str(source),
        "--version",
        "v1.0.0",
        answers="y\n",
        env=env,
    )

    assert f"Use existing private Factory {owner_repo}" in result.stdout
    if compatible:
        # THEN the workspace comes from GitHub with its old history and registry.
        assert result.returncode == 0, result.stdout + result.stderr
        assert (destination / "projects.yaml").read_text() == registry
        assert log(destination) == log(remote)
        assert (
            git(destination, "config", "remote.origin.url").stdout.strip() == remote_url
        )
    else:
        # THEN an unrelated repository leaves the destination unused.
        assert result.returncode == 1, result.stdout + result.stderr
        assert "not a compatible Factory workspace" in result.stderr
        assert not destination.exists()
    assert recorded()[calls_before_onboarding:] == [
        ["api", "--hostname", "github.com", "user", "-q", ".login"],
        ["repo", "view", owner_repo, "--json", "visibility"],
    ]


def test_init_commits_factory_and_backs_it_up_privately(workspace, github):
    environment, recorded, remote = github
    _, destination = workspace
    # WHEN a new Factory is created with --github and the owner accepts the backup.
    result = initialize(workspace, "--github", env=environment, answers="\n")
    # THEN its files form the first commit, authored as the connected GitHub account.
    assert result.returncode == 0, result.stdout + result.stderr
    assert log(destination) == [
        "example-owner <42+example-owner@users.noreply.github.com>|chore: create Factory"
    ]
    tracked = git(destination, "ls-files").stdout.split()
    assert {".copier-answers.yml", "projects.yaml", ".startup-factory.yml"} <= set(
        tracked
    )
    assert git(destination, "status", "--porcelain").stdout == ""
    # AND a private repository named after the folder holds that commit.
    created = [call for call in recorded() if call[:2] == ["repo", "create"]]
    assert created == [
        [
            "repo",
            "create",
            "example-owner/owner-s-factory",
            "--private",
            "--source",
            str(destination),
            "--push",
        ]
    ]
    assert log(remote) == log(destination)
    assert "https://github.com/example-owner/owner-s-factory" in result.stdout
    # WHEN init runs again, THEN nothing is committed or created twice.
    again = initialize(workspace, "--github", env=environment, answers="\n")
    assert again.returncode == 0, again.stderr
    assert len(log(destination)) == 1
    assert len([call for call in recorded() if call[:2] == ["repo", "create"]]) == 1
    assert "origin is already configured" in again.stdout


def test_registration_is_committed_and_pushed_to_the_factory_repository(
    workspace, github
):
    environment, _recorded, remote = github
    assert (
        initialize(workspace, "--github", env=environment, answers="\n").returncode == 0
    )
    _, destination = workspace
    project = project_in(destination)
    # WHEN a startup is registered, THEN only the registry change is recorded and pushed.
    (destination / "owner-notes.md").write_text("not committed")
    result = cli(destination, "factory", "register", str(project), env=environment)
    assert result.returncode == 0, result.stderr
    assert log(destination, "-1") == [
        "example-owner <42+example-owner@users.noreply.github.com>|chore: register example-app"
    ]
    assert git(destination, "show", "--name-only", "--format=").stdout.split() == [
        "projects.yaml"
    ]
    assert "?? owner-notes.md" in git(destination, "status", "--porcelain").stdout
    assert log(remote) == log(destination)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"GH_EXISTING": "1"}, "already exists (public); nothing was changed"),
        (
            {
                "GH_LOGIN": "",
                "GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_KEY_0": "user.name",
                "GIT_CONFIG_VALUE_0": "Owner",
                "GIT_CONFIG_KEY_1": "user.email",
                "GIT_CONFIG_VALUE_1": "owner@example.invalid",
            },
            "GitHub is not connected; your Factory stays local",
        ),
        ({"GH_LOGIN": "", "NO_AUTHOR": "1"}, "Git has no author yet"),
        ({"ANSWER": "n"}, "Your Factory stays local. Later: gh repo create"),
    ],
)
def test_factory_stays_local_when_github_is_unavailable_or_declined(
    workspace, github, change, message
):
    environment, recorded, remote = github
    answer = change.pop("ANSWER", "")
    no_author = change.pop("NO_AUTHOR", None)
    source, destination = workspace
    # WHEN the backup cannot or should not be created.
    result = cli(
        source.parent,
        "factory",
        "init",
        "--template",
        str(source),
        "--version",
        "v1.0.0",
        "--project-dir",
        str(destination),
        "--github",
        answers=answer + "\n",
        env={**environment, **change},
    )
    # THEN setup still succeeds, the local history exists and GitHub is untouched.
    assert result.returncode == 0, result.stdout + result.stderr
    assert message in result.stdout + result.stderr
    assert git(destination, "remote").stdout == ""
    assert not remote.exists()
    assert not [call for call in recorded() if call[:2] == ["repo", "create"]]
    if no_author:
        # Without any author, files are staged and the owner is told what to set.
        assert "commit the Factory files first" in result.stdout
        assert git(destination, "diff", "--cached", "--name-only").stdout
        # WHEN rerun once an author is available, THEN the first commit is made.
        rerun = initialize(workspace, env=environment, answers="n\n")
        assert rerun.returncode == 0, rerun.stdout + rerun.stderr
        assert log(destination)[0].endswith("|chore: create Factory")
    else:
        assert len(log(destination)) == 1


def test_existing_factory_without_git_is_versioned_after_confirmation(
    workspace, github
):
    environment, recorded, remote = github
    source, destination = workspace
    # GIVEN a Factory folder created without Git and without saved CLI progress.
    assert initialize(workspace).returncode == 0
    shutil.rmtree(destination / ".git")
    # Saved progress lives in the macOS or XDG configuration folder.
    for state in source.parent.glob("state-*/**/state.json"):
        state.unlink()
    (destination / "owner-notes.md").write_text("keep")
    arguments = (
        "factory",
        "init",
        "--template",
        str(source),
        "--version",
        "v1.0.0",
        "--project-dir",
        str(destination),
        "--github",
    )
    # WHEN the owner declines the commit, THEN the folder stays untouched.
    declined = cli(source.parent, *arguments, answers="n\n", env=environment)
    assert declined.returncode == 0, declined.stdout + declined.stderr
    assert "not a Git repository yet" in declined.stdout
    assert not (destination / ".git").exists()
    assert not recorded()
    # WHEN the owner accepts both questions, THEN owner files are committed and backed up.
    accepted = cli(source.parent, *arguments, answers="y\ny\n", env=environment)
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
    assert "owner-notes.md" in git(destination, "ls-files").stdout.split()
    assert log(remote) == log(destination)


def test_onboard_existing_hub_checks_pilot_before_creating_a_startup(tmp_path):
    # GIVEN an existing portfolio and a GitHub access check that fails transiently.
    hub = tmp_path / "hub"
    hub.mkdir()
    (hub / ".startup-factory.yml").write_text("schema: 1\n")
    (hub / ".copier-answers.yml").write_text(
        "_src_path: https://github.com/Deploy-your-Startup/startup-factory-template.git\n"
    )
    registry = "projects: [{name: demo, repo: 'git@github.com:example/demo.git'}]\n"
    (hub / "projects.yaml").write_text(registry)
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\necho 'service unavailable' >&2\nexit 1\n")
    gh.chmod(0o755)
    docker = tmp_path / "docker"
    docker.write_text("#!/bin/sh\nexit 1\n")
    docker.chmod(0o755)
    # WHEN a user accepts the current hub as the installer's default.
    result = cli(hub, "factory", "onboard", answers="\n", env={"PATH": str(tmp_path)})
    # THEN a transient failure is actionable and does not create another startup.
    assert result.returncode == 1
    assert "Could not check Factory app access" in result.stderr
    assert (hub / "projects.yaml").read_text() == registry
    assert not (hub / "projects").exists()


def test_register_retries_hub_connection_after_registry_is_saved(
    workspace, tmp_path, monkeypatch
):
    from click.testing import CliRunner

    from cli import factory_app
    from cli.startup import cli as entrypoint

    assert initialize(workspace).returncode == 0
    source, hub = workspace
    project = project_in(hub)
    bindings = Path.home() / ".local/share/startup/factory-bindings"
    bindings.mkdir(parents=True)
    key = hashlib.sha256(str(hub.resolve()).encode()).hexdigest()
    (bindings / f"{key}.json").write_text(
        json.dumps(
            {
                "hub": str(hub.resolve()),
                "checkout": str(source),
                "port": 8788,
                "local_checkouts": True,
            }
        )
    )
    monkeypatch.setattr(
        factory_app, "REVISION", git(source, "rev-parse", "HEAD").stdout.strip()
    )
    # GIVEN a bound Hub with no portfolio playbook, the Hub owns the defaults.
    # Record the external runtime invocation and fail once after registration.
    tools = tmp_path / "runtime"
    tools.mkdir()
    log = tools / "calls"
    runner = tools / "uv"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        f"log = Path({str(log)!r})\n"
        "retry = log.exists()\n"
        "with log.open('a') as f: print(json.dumps(sys.argv[1:]), file=f)\n"
        "sys.exit(0 if retry else 1)\n"
    )
    runner.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools) + os.pathsep + os.environ["PATH"])
    args = ["factory", "register", str(project)]
    failed = CliRunner().invoke(entrypoint, args)
    assert failed.exit_code != 0 and "Hub onboarding failed" in failed.output
    saved = (hub / "projects.yaml").read_bytes()
    retry = CliRunner().invoke(entrypoint, args)
    assert retry.exit_code == 0, retry.output
    assert (hub / "projects.yaml").read_bytes() == saved
    assert yaml.safe_load(saved)["projects"][0]["name"] == project.name
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 2 and calls[0] == calls[1]
    assert "--playbook" not in calls[0]
    assert calls[0][-6:] == [
        "scripts/onboard-portfolio.py",
        "--hub",
        str(hub),
        "--port",
        "8788",
        "--local-checkouts",
    ]

    # A different revision still fails before any Hub commands can run.
    git(
        source,
        "-c",
        "user.name=Factory tests",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "Unreviewed Hub",
    )
    unknown = CliRunner().invoke(entrypoint, args)
    assert unknown.exit_code != 0
    assert "Hub version differs" in unknown.output
    assert len(log.read_text().splitlines()) == 2

    # A recognized older pin suggests explicit onboarding without running the Hub.
    installed = git(source, "rev-parse", "HEAD").stdout.strip()
    monkeypatch.setattr(factory_app, "UPGRADE_FROM", {installed})
    outdated = CliRunner().invoke(entrypoint, args)
    assert outdated.exit_code != 0 and "--upgrade-hub" in outdated.output
    assert len(log.read_text().splitlines()) == 2


@pytest.mark.parametrize("installed", ["older", "previous", "unknown", "diverged"])
def test_onboard_upgrades_only_a_clean_previous_hub(tmp_path, monkeypatch, installed):
    from click.testing import CliRunner

    from cli import factory_app
    from cli.startup import cli as entrypoint

    # GIVEN a portfolio, its previous Hub and a local stand-in for the public remote.
    hub = tmp_path / "Factory"
    hub.mkdir()
    (hub / ".startup-factory.yml").write_text("schema: 1\n")
    (hub / ".copier-answers.yml").write_text(
        "_src_path: https://github.com/Deploy-your-Startup/startup-factory-template.git\n"
    )
    (hub / "projects.yaml").write_text("projects: []\ntooling: []\n")
    (hub / "factory.yaml").write_text("extends: hub\n")
    remote = tmp_path / "remote"
    remote.mkdir()
    git(remote, "init", "-b", "main")
    git(remote, "config", "user.name", "Factory test")
    git(remote, "config", "user.email", "test@example.invalid")
    (remote / ".gitignore").write_text(".local/\n")
    (remote / "README.md").write_text("previous")
    git(remote, "add", ".")
    git(remote, "commit", "-m", "older")
    older = git(remote, "rev-parse", "HEAD").stdout.strip()
    git(remote, "commit", "--allow-empty", "-m", "unknown")
    unknown = git(remote, "rev-parse", "HEAD").stdout.strip()
    git(remote, "commit", "--allow-empty", "-m", "previous")
    previous = git(remote, "rev-parse", "HEAD").stdout.strip()
    root = Path.home() / ".local/share/startup/factory-app"
    git(tmp_path, "clone", str(remote), str(root))
    head = {"older": older, "unknown": unknown}.get(installed, previous)
    git(root, "checkout", "--detach", head)
    if installed == "diverged":
        # Only the older pin is an ancestor of this target, not the installed pin.
        git(remote, "checkout", "--detach", older)
    git(
        root,
        "remote",
        "set-url",
        "origin",
        f"git@github.com:{factory_app.REPOSITORY}.git",
    )
    git(
        root,
        "config",
        f"url.{remote}.insteadOf",
        f"https://github.com/{factory_app.REPOSITORY}.git",
    )
    (remote / "README.md").write_text("current")
    (remote / "scripts").mkdir()
    # Stop at the external app boundary before any Docker services are started.
    (remote / "scripts/start-compose.py").write_text(
        "from pathlib import Path\nPath('.local/started').touch()\nraise SystemExit(1)\n"
    )
    git(remote, "add", ".")
    git(remote, "commit", "-m", "current")
    current = git(remote, "rev-parse", "HEAD").stdout.strip()
    monkeypatch.setattr(factory_app, "UPGRADE_FROM", {older, previous})
    monkeypatch.setattr(factory_app, "REVISION", current)
    for name, status in (("gh", 0), ("docker", 1)):
        tool = tmp_path / name
        tool.write_text(f"#!/bin/sh\nexit {status}\n")
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    data = root / ".local/compose"
    data.mkdir(parents=True)
    (data / "owner-data").write_text("saved")
    binding = root / ".local/onboard-hub.json"
    binding.write_text(json.dumps(str(hub.resolve())))
    args = ["factory", "onboard", "--project-dir", str(hub)]
    runner = CliRunner()

    # WHEN a clean but unrecognized ancestor is present THEN even opt-in stops.
    if installed == "unknown":
        result = runner.invoke(entrypoint, [*args, "--upgrade-hub"])
        assert result.exit_code != 0 and "Existing files preserved" in result.output
        assert git(root, "rev-parse", "HEAD").stdout.strip() == head
        assert not (root / ".local/started").exists()
        return

    # WHEN an existing owner runs normal onboarding THEN the upgrade is opt-in.
    result = runner.invoke(entrypoint, args)
    assert result.exit_code != 0 and "--upgrade-hub" in result.output
    assert git(root, "rev-parse", "HEAD").stdout.strip() == head
    args.append("--upgrade-hub")
    binding.write_text(json.dumps(str(tmp_path / "other")))
    assert "different portfolio" in runner.invoke(entrypoint, args).output
    binding.write_text(json.dumps(str(hub.resolve())))
    for name in ("README.md", "untracked.txt"):
        file = root / name
        file.write_text("owner edits")
        result = runner.invoke(entrypoint, args)
        assert result.exit_code != 0 and "local changes" in result.output
        assert file.read_text() == "owner edits"
        if name == "README.md":
            file.write_text("previous")
        else:
            file.unlink()
    assert git(root, "rev-parse", "HEAD").stdout.strip() == head

    # WHEN explicitly upgraded THEN only a descendant may run, preserving owner data.
    result = runner.invoke(entrypoint, args)
    assert "Local Factory setup failed" in result.output
    assert git(root, "cat-file", "-t", current).stdout.strip() == "commit"
    if installed == "diverged":
        assert not (root / ".local/started").exists()
        assert git(root, "rev-parse", "HEAD").stdout.strip() == head
    else:
        assert (root / ".local/started").exists()
        assert git(root, "rev-parse", "HEAD").stdout.strip() == current
    assert (data / "owner-data").read_text() == "saved"
    assert json.loads(binding.read_text()) == str(hub.resolve())


def test_recreate_after_deleting_portfolio(workspace):
    source, destination = workspace
    assert initialize(workspace).returncode == 0
    destination.rename(source.parent / "archived")
    result = initialize(workspace)
    assert result.returncode == 0, result.stderr
    assert (destination / "projects.yaml").is_file()


def test_agent_onboarding_requires_budget_before_setup(tmp_path):
    result = cli(
        tmp_path,
        "factory",
        "onboard",
        "--yes",
        "--project-dir",
        str(tmp_path / "new"),
        "--base-domain",
        "hello.example.com",
    )
    assert result.returncode != 0 and "--max-monthly-cost" in result.stderr
    assert not (tmp_path / "new").exists()


def test_second_portfolio_keeps_primary_and_guides_first_app(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from cli import bootstrap_command, factory_app
    from cli.startup import cli as entrypoint

    primary = Path.home() / ".local/share/startup/factory-app"
    (primary / ".local").mkdir(parents=True)
    marker = primary / ".local/onboard-hub.json"
    marker.write_text(json.dumps(str(tmp_path / "primary")))
    hub = tmp_path / "second"
    hub.mkdir()
    (hub / ".startup-factory.yml").write_text("schema: 1\n")
    (hub / ".copier-answers.yml").write_text(
        "_src_path: https://github.com/Deploy-your-Startup/startup-factory-template.git\n"
    )
    (hub / "projects.yaml").write_text("projects: []\n")
    key = hashlib.sha256(str(hub.resolve()).encode()).hexdigest()
    root = primary.parent / "instances" / key
    (root / "scripts").mkdir(parents=True)
    git(root, "init", "-b", "main")
    git(
        root,
        "remote",
        "add",
        "origin",
        f"https://github.com/{factory_app.REPOSITORY}.git",
    )
    (root / "scripts/start-compose.py").write_text(
        "import sys,pathlib\n"
        "if not pathlib.Path('.local/network-subnet').exists():\n"
        "    sys.exit('all predefined address pools have been fully subnetted')\n"
        "import os,pathlib\npathlib.Path('.local/project').write_text(os.environ['COMPOSE_PROJECT_NAME'])\n"
    )
    git(root, "add", ".")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        "fixture",
    )
    monkeypatch.setattr(
        factory_app, "REVISION", git(root, "rev-parse", "HEAD").stdout.strip()
    )
    for name, cmd in {
        "docker": "exit 1",
        "gh": "echo owner",
        "uv": 'echo "$@" > .local/import',
    }.items():
        tool = tmp_path / name
        tool.write_text("#!/bin/sh\n" + cmd + "\n")
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.delenv("FACTORY_GITHUB_TOKEN", raising=False)
    opened = []
    monkeypatch.setattr(factory_app.webbrowser, "open", opened.append)
    plans = []

    def capture(options):
        plans.append(options)
        raise SystemExit(0)

    monkeypatch.setattr(bootstrap_command, "run_bootstrap", capture)
    runner = CliRunner()
    args = ["factory", "onboard", "--project-dir", str(hub)]
    for extra, answers in [
        ([], "app.example.com\n"),
        (["--yes", "--base-domain", "app.example.com", "--max-monthly-cost", "25"], ""),
    ]:
        result = runner.invoke(entrypoint, args + extra, input=answers)
        assert result.exit_code == 0, (result.output, result.exception)
    assert [plan.assume_yes for plan in plans] == [False, True]
    assert all(
        plan.domain_owned
        and plan.cheapest_available
        and plan.factory_defaults
        and plan.project_name == "app"
        and plan.provider == "hetzner"
        for plan in plans
    )
    assert plans[1].max_monthly_cost == "25"
    port = (root / ".local/ui-port").read_text()
    assert int(port) > 8787 and opened == [f"http://127.0.0.1:{port}/?setup=model"] * 2
    assert f"--port {port} --local-checkouts" in (root / ".local/import").read_text()
    assert (root / ".local/project").read_text() == "startup-factory-" + key[:16]
    config = (root / ".local/onboard-compose.yaml").read_text()
    assert "subnet: 10." in config and "/27" in config
    assert factory_app.WINDMILL_DIST in config and "@sha256:" in config
    assert f"127.0.0.1:{port}:{port}" in config and "read_only: true" in config
    assert json.loads(marker.read_text()) == str(tmp_path / "primary")
    assert not (primary / ".local/project").exists()
    (hub / "projects.yaml").write_text(
        "projects: [{name: app, repo: 'https://github.com/owner/app.git'}]\n"
    )
    assert runner.invoke(entrypoint, args).exit_code == 0
    assert len(plans) == 2
