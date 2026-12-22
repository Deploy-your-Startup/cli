"""Exercise the public remote command with pinned host keys and a real SSH server."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from cli.remote_factory.images import REVISION
from tests.test_shared_cluster_data_integration import _wait_for_ssh, docker
from tests.test_shared_cluster_data_integration import master as master

ROOT = Path(__file__).resolve().parents[1]
K3S = """#!/bin/sh
set -eu
case "$*" in
  'secrets-encrypt status --output json') echo '{"enable":true}';;
  'kubectl get storageclass local-path') exit 0;;
  'kubectl get nodes -o json') echo '{"items":[{"status":{"nodeInfo":{"architecture":"amd64"},"conditions":[{"type":"Ready","status":"True"}]}}]}';;
  'kubectl get ns -o json') cat /tmp/namespaces;;
  *'rollout status deployment/'*) exit 0;;
  *'exec -i deploy/db -- psql '*) cat >/dev/null; echo t;;
  *'exec -i deploy/windmill -- python -') cat >/dev/null; echo fake-sensitive-output
    if [ ! -f /tmp/serving ]; then touch /tmp/serving; exit 1; fi;;
  *) echo unexpected >/tmp/mutated; exit 1;;
esac
"""


def invoke(tmp_path, *args):
    return subprocess.run(
        [sys.executable, "-m", "cli.startup", "factory", "remote", *args],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "PYTHONPATH": str(ROOT / "src"),
        },
        input="n\n",
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )


def test_refuse_non_tailnet_and_option_injection(tmp_path):
    for host in ("--version", "example.invalid", "127.0.0.1", "admin@server", "vm;id"):
        response = invoke(tmp_path, "install", "--host", host, "--yes")
        assert response.returncode and "Tailscale" in response.stderr
    ts = tmp_path / "tailscale"
    ts.write_text('#!/bin/sh\necho \'{"BackendState":"Running","Peer":{}}\'\n')
    ts.chmod(0o700)
    assert invoke(tmp_path, "status", "--host", "unlisted").returncode


def test_private_ssh_preflight_refusal_and_repeat_install(tmp_path, master):
    container, port = master
    _wait_for_ssh(port)
    key = tmp_path / "id"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True
    )
    docker(
        "cp", str(key.with_suffix(".pub")), container + ":/root/.ssh/authorized_keys"
    )
    docker("exec", container, "chown", "root:root", "/root/.ssh/authorized_keys")
    k3s = tmp_path / "k3s"
    k3s.write_text(K3S)
    k3s.chmod(0o755)
    docker("cp", str(k3s), container + ":/usr/bin/k3s")
    ts = tmp_path / "tailscale"
    ts.write_text("""#!/bin/sh
echo '{"BackendState":"Running","Peer":{"a":{"Online":true,"DNSName":"pilot.example.","TailscaleIPs":["100.64.0.4"]}}}'
""")
    ts.chmod(0o700)
    known = tmp_path / "known"
    ssh = tmp_path / "ssh"
    ssh.write_text(f"""#!/bin/sh
exec "{shutil.which("ssh")}" -F /dev/null -p {port} -i "{key}" -o HostName=127.0.0.1 -o IdentitiesOnly=yes -o "UserKnownHostsFile={known}" "$@"
""")
    ssh.chmod(0o700)
    args = ("install", "--host", "pilot")
    assert invoke(tmp_path, *args, "--dry-run").returncode
    known.write_text(
        "pilot "
        + docker("exec", container, "cat", "/etc/ssh/ssh_host_ed25519_key.pub").stdout
    )

    def namespaces(items):
        import json

        docker(
            "exec",
            "-i",
            container,
            "sh",
            "-c",
            "cat >/tmp/namespaces",
            input=json.dumps({"items": items}),
        )

    namespaces([])
    response = invoke(tmp_path, *args, "--dry-run")
    assert response.returncode == 0, response.stderr
    assert "Dry run complete" in response.stdout
    assert invoke(tmp_path, *args).returncode
    ns: dict = {"metadata": {"name": "factory-hub"}}
    namespaces([ns])
    assert "Refusing" in invoke(tmp_path, *args, "--yes").stderr
    labels = {
        "startup.dev/hub": REVISION,
        "startup.dev/phase": "ready",
    }
    namespaces([{"metadata": {"name": "factory-hub", "labels": labels}}])
    response = invoke(tmp_path, *args, "--yes")
    assert response.returncode == 0 and "No changes made" in response.stdout
    assert "fake-sensitive-output" not in response.stdout + response.stderr
    docker("exec", container, "test", "!", "-e", "/tmp/mutated")

    # GIVEN an existing Hub, the isolated order namespace must never authorize writes.
    hub = {"metadata": {"name": "factory-hub", "labels": labels}}
    runner = {
        "metadata": {
            "name": "factory-runners",
            "labels": {
                "startup.dev/runner-pilot": "true",
                "pod-security.kubernetes.io/enforce": "restricted",
            },
        }
    }
    status = ("status", "--host", "pilot")
    for items in ([runner, hub], [hub, runner]):
        namespaces(items)
        response = invoke(tmp_path, *status)
        assert response.returncode == 0, response.stderr
        assert "Refusing" in invoke(tmp_path, *args, "--yes").stderr
    namespaces([runner])
    assert invoke(tmp_path, *status).returncode
    namespaces([hub, runner, {"metadata": {"name": "unrelated"}}])
    assert invoke(tmp_path, *status).returncode
    for label in runner["metadata"]["labels"]:
        invalid = dict(runner["metadata"]["labels"])
        invalid.pop(label)
        namespaces([hub, {"metadata": {"name": "factory-runners", "labels": invalid}}])
        assert invoke(tmp_path, *status).returncode
    docker("exec", container, "test", "!", "-e", "/tmp/mutated")


def test_up_validates_private_declaration_before_vault_or_cloud(tmp_path):
    # GIVEN a trusted project with no provisioned infrastructure
    root = tmp_path / "deployment"
    (root / "group_vars").mkdir(parents=True)
    (root / "playbook.yml").write_text("---\n[]\n")
    declaration = root / "factory-hub.yml"
    plan = "dedicated: true\nhost: factory-master-0\nenvironment: production\n"
    declaration.write_text(plan)
    # WHEN a public or attached project asks to provision THEN refuse before setup
    assert invoke(tmp_path, "up", "--provision", "--yes").returncode
    (root / "group_vars/production.yml").write_text("network_mode: private\n")
    (root / "cluster.yml").write_text("managed: false\nowner: other\n")
    assert invoke(tmp_path, "up", "--provision", "--yes").returncode
    (root / "cluster.yml").unlink()
    declaration.write_text(plan.replace("factory-master-0", "outside.invalid"))
    assert invoke(tmp_path, "up", "--dry-run").returncode
    declaration.write_text(plan)
    # WHEN planning or declining THEN leave the deployment untouched
    result = invoke(tmp_path, "up", "--provision", "--dry-run")
    assert result.returncode == 0 and "factory-master-0" in result.stdout
    assert invoke(tmp_path, "up", "--provision").returncode
    assert not (root / ".shared-roles").exists()


def test_private_build_exports_only_readable_pinned_sources(tmp_path):
    from cli.remote_factory.images import export_tree

    # GIVEN a private operator umask and uncommitted local changes
    repo = tmp_path / "source"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    git("init", "-q")
    script = repo / "serve-ui.mjs"
    script.write_text("pinned")
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "base",
    )
    revision = git("rev-parse", "HEAD")
    script.write_text("dirty")
    (repo / ".env").write_text("private")
    # WHEN exporting the pinned revision THEN only tracked files reach the non-root image.
    previous = os.umask(0o077)
    try:
        export_tree(tmp_path, str(repo), revision)
    finally:
        os.umask(previous)
    tree = tmp_path / "hub"
    assert list(tree.iterdir()) == [tree / script.name]
    assert (tree / script.name).read_text() == "pinned"
    assert (tree / script.name).stat().st_mode & 0o004
