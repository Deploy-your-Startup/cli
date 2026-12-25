"""Run `startup ssh` against disposable Ubuntu nodes with real OpenSSH and systemd."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

SOURCE = Path(__file__).resolve().parents[1] / "src"
PASSWORD = "synthetic-integration-password"
POLICY = "/etc/ssh/sshd_config.d/00-startup-ssh.conf"
CLASSICAL = "-oKexAlgorithms=curve25519-sha256"
# With Docker's high open-file limit, apt in Debian testing stalls for minutes.
# Ubuntu starts OpenSSH through its socket, as the nodes in production do.
# Debian mounts an empty /tmp at boot, which would hide the test's files on Linux.
DOCKERFILE = """FROM @BASE@
RUN ulimit -n 1024 && apt-get update \\
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd openssh-server openssh-client \\
 && printf 'PermitRootLogin prohibit-password\\nPasswordAuthentication yes\\n' > /etc/ssh/sshd_config.d/50-fixture.conf \\
 && systemctl disable ssh.service && systemctl enable ssh.socket \\
 && systemctl mask tmp.mount \\
 && mkdir -p /root/.ssh /etc/systemd/system/ssh.service.d && chmod 700 /root/.ssh
CMD ["/usr/lib/systemd/systemd"]
"""
# Reload hooks that remove keys while the managed policy exists. They stand for
# any reason why a login stops working after the change.
LOSE_ALL_KEYS = "mv authorized_keys saved"
LOSE_DEPLOY_KEY = "cp authorized_keys saved; grep -v deploy-key saved > authorized_keys"


def run(*command, check=True, timeout=300, **kwargs):
    return subprocess.run(
        [str(part) for part in command],
        text=True,
        capture_output=True,
        timeout=timeout,
        check=check,
        **kwargs,
    )


def wait(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.5)
    return False


@pytest.fixture(scope="module")
def images(tmp_path_factory):
    if not shutil.which("docker") or run("docker", "info", check=False).returncode:
        pytest.skip("needs a running Docker daemon for the SSH node")
    built = {}

    def build(base):
        if base not in built:
            context = tmp_path_factory.mktemp("ssh-node")
            (context / "Dockerfile").write_text(DOCKERFILE.replace("@BASE@", base))
            run(
                *("docker", "build", "--iidfile", context / "id", context),
            )
            built[base] = (context / "id").read_text().strip()
        return built[base]

    return build


class Server:
    """One disposable node and a real project that deploys to it."""

    def __init__(self, container, port, files):
        self.container, self.port, self.files = container, port, files
        self.project = files / "deployment"
        self.env = {}

    def sh(self, script, check=True):
        return run("docker", "exec", self.container, "sh", "-c", script, check=check)

    def login(self, identity, *options):
        return run(
            *("ssh", "-F", "/dev/null", "-n", "-oBatchMode=yes"),
            *("-oIdentitiesOnly=yes", "-oIdentityAgent=none", "-oConnectTimeout=5"),
            "-oStrictHostKeyChecking=accept-new",
            f"-oUserKnownHostsFile={self.files / 'known_hosts'}",
            *options,
            *("-i", self.files / identity, "-p", self.port, "root@127.0.0.1", "true"),
            check=False,
        )

    def works(self, identity, *options):
        return self.login(identity, *options).returncode == 0

    def unchanged(self):
        return (
            self.sh(f"test ! -e {POLICY}", check=False).returncode == 0
            and self.works("operator", CLASSICAL)
            and self.works("deploy")
            and "password" in self.login("stranger").stderr
        )

    def fault(self, command):
        hook = (
            f"cd /root/.ssh; if [ -f {POLICY} ]; then {command}; "
            "elif [ -f saved ]; then mv saved authorized_keys; fi"
        )
        self.sh(
            "cat > /etc/systemd/system/ssh.service.d/fault.conf <<'EOF'\n"
            f"[Service]\nExecReload=/bin/sh -c '{hook}'\nEOF\nsystemctl daemon-reload"
        )

    def startup(self, *arguments):
        return run(
            *(sys.executable, "-m", "cli.startup", "ssh", *arguments),
            *("--working-directory", self.project),
            cwd=self.files,
            env=self.env,
            check=False,
        )


def vault(files, name, content):
    password = files / "vault-password"
    password.write_text(PASSWORD)
    encrypted = run(
        Path(sys.executable).parent / "ansible-vault",
        *("encrypt", "--vault-password-file", password, "--output", "-"),
        input=content,
    ).stdout
    password.unlink()
    (files / "deployment" / name).write_text(encrypted)


def commit(directory):
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
    run("git", "init", "-q", "-b", "main", cwd=directory)
    run("git", "add", ".", cwd=directory)
    run("git", *identity, "commit", "-q", "-m", "state", cwd=directory)


def shared_release(files):
    """The external release boundary; `startup ssh` uses only its Ansible setup."""
    source = files / "shared"
    (source / "roles").mkdir(parents=True)
    (source / "roles/README.md").write_text("roles\n")
    (source / "ansible.cfg").write_text("[defaults]\n")
    commit(source)
    return source.as_uri()


@pytest.fixture(params=["hcloud"])
def server(images, tmp_path, request):
    # `openssh-10.6` stands for the release that adds hybrid login keys. Its node
    # also serves as the operator's computer, so client and server support them.
    modern = request.param == "openssh-10.6"
    image = images("debian:forky-slim" if modern else "ubuntu:26.04")
    for name in ("operator", "deploy", "stranger"):
        run(
            *("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"{name}-key"),
            *("-f", tmp_path / name),
        )
    container = run(
        *("docker", "run", "-d", "--rm", "--privileged", "--cgroupns=private"),
        *("--tmpfs", "/run", "--tmpfs", "/run/lock", "-p", "127.0.0.1::22"),
        *("-v", f"{tmp_path}:{tmp_path}", image),
    ).stdout.strip()
    try:
        port = run("docker", "port", container, "22/tcp").stdout.split(":")[-1].strip()
        server = Server(container, port, tmp_path)
        keys = "".join(
            (tmp_path / f"{name}.pub").read_text() for name in ("operator", "deploy")
        )
        server.sh(f"cat > /root/.ssh/authorized_keys <<'EOF'\n{keys}EOF")
        server.project.mkdir()
        inventory = {
            "ansible_host": "127.0.0.1",
            "ansible_port": 22 if modern else int(port),
        }
        # A static file replaces only the Hetzner API lookup.
        (
            server.project
            / f"inventory.{'byos' if request.param == 'byos' else 'hcloud'}.yml"
        ).write_text(
            yaml.safe_dump(
                {
                    "all": {
                        "children": {
                            "production": {"hosts": {"node-a": inventory}},
                        }
                    }
                }
            )
        )
        vault(tmp_path, "ci_ssh_key", (tmp_path / "deploy").read_text())
        vault(tmp_path, "hcloud_token_production", "synthetic-token\n")
        # The operator's personal SSH setup: an own key and known_hosts. The
        # isolated deploy key login must not pick up the operator's key.
        binaries = tmp_path / "bin"
        binaries.mkdir()
        (binaries / "ssh").write_text(
            "#!/bin/sh\n"
            f"real={'ssh-in-node' if modern else shutil.which('ssh')}\n"
            '[ "$1" = -Q ] && exec "$real" "$@"\n'
            f'known="-oUserKnownHostsFile={tmp_path / "known_hosts"}"\n'
            '[ "$1" = -F ] && exec "$real" "$known" "$@"\n'
            f'[ -f {server.project}/inventory.byos.yml ] && exec "$real" "$known" "$@"\n'
            f'exec "$real" "$known" -oIdentityAgent=none -i {tmp_path / "operator"} "$@"\n'
        )
        (binaries / "ssh").chmod(0o755)
        if modern:
            node = f"docker exec -i {container}"
            (binaries / "ssh-in-node").write_text(f'#!/bin/sh\nexec {node} ssh "$@"\n')
            # The node writes as root; on Linux the test must own its new keys.
            owner = f"{os.getuid()}:{os.getgid()}"
            (binaries / "ssh-keygen").write_text(
                f'#!/bin/sh\n{node} ssh-keygen "$@" || exit\n'
                'for path in "$@"; do :; done\n'
                f'[ ! -f "$path.pub" ] || {node} chown {owner} "$path" "$path.pub"\n'
            )
            for name in ("ssh-in-node", "ssh-keygen"):
                (binaries / name).chmod(0o755)
        variables = server.project / "group_vars/all.yml"
        variables.parent.mkdir()
        variables.write_text(
            "ssh_public_keys:\n"
            '  - name: "{{ project_name }}_ci_key"\n'
            f"    key: {(tmp_path / 'deploy.pub').read_text()}"
            '  - name: "{{ project_name }}_user_key"\n'
            f"    key: {(tmp_path / 'operator.pub').read_text()}"
            "\n# kept comment\nsecret: !vault |\n  $ANSIBLE_VAULT;1.1;AES256\n  6162\n"
        )
        commit(server.project)
        server.env = {
            **os.environ,
            "PATH": f"{binaries}:{os.environ['PATH']}",
            "PYTHONPATH": str(SOURCE),
            "STARTUP_VAULT_PASSWORD": PASSWORD,
            "STARTUP_DISABLE_KEYCHAIN_VAULT": "1",
            "STARTUP_ANSIBLE_REPO_URL": shared_release(tmp_path),
            "UV_PROJECT_ENVIRONMENT": str(Path(sys.executable).parent.parent),
            "UV_NO_SYNC": "1",
            # Temporary key files must be visible to the node's OpenSSH client.
            "TMPDIR": str(tmp_path),
        }
        assert wait(lambda: server.works("operator"), 40), server.login("operator")
        yield server
    finally:
        run("docker", "rm", "-f", container, check=False)


def test_status_and_preview_change_nothing(server):
    # GIVEN a node with Ubuntu's policy, WHEN it is inspected and previewed.
    status = server.startup("status")
    preview = server.startup("harden")

    # THEN both report the real state and leave the node as it was.
    for result in (status, preview):
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Password login:          on" in result.stdout
        assert "Classical key exchange:  on" in result.stdout
        assert "both log in" in result.stdout
        assert "not possible yet, the server needs OpenSSH 10.6" in result.stdout
        assert PASSWORD not in result.stdout + result.stderr
    assert "KexAlgorithms mlkem768x25519-sha256" in preview.stdout
    assert "Preview only" in preview.stdout
    assert server.unchanged()


@pytest.mark.parametrize("server", ["hcloud", "byos", "openssh-10.6"], indirect=True)
def test_harden_is_repeatable_and_reversible(server):
    # GIVEN a Hetzner, bring-your-own or newer server, WHEN it is hardened twice.
    first = server.startup("harden", "--execute")
    assert first.returncode == 0, first.stdout + first.stderr
    second = server.startup("harden", "--execute")

    # THEN both keys log in, weaker methods are refused, the rollback is
    # cancelled and the second run has nothing to do.
    assert second.returncode == 0, second.stdout + second.stderr
    assert "Nothing to change" in second.stdout
    assert server.works("operator")
    assert server.works("deploy")
    assert "no matching key exchange" in server.login("operator", CLASSICAL).stderr
    assert "Permission denied (publickey)" in server.login("stranger").stderr
    timer = server.sh("systemctl is-active startup-ssh-rollback.timer", check=False)
    assert timer.stdout.strip() == "inactive"

    # WHEN it is reverted, THEN Ubuntu's policy is active again.
    reverted = server.startup("harden", "--revert", "--execute")
    assert reverted.returncode == 0, reverted.stdout + reverted.stderr
    assert server.unchanged()


def test_unknown_deploy_key_stops_before_any_change(server):
    # GIVEN a vaulted deploy key that cannot log in, WHEN hardening.
    vault(server.files, "ci_ssh_key", (server.files / "stranger").read_text())
    result = server.startup("harden", "--execute")

    # THEN the operator's own working key does not hide the problem.
    assert result.returncode != 0
    assert "Deploy key login failed" in result.stderr
    assert "Nothing was changed" in result.stderr
    assert server.unchanged()


def test_overriding_setting_is_restored_before_it_is_loaded(server):
    # GIVEN an earlier drop-in that wins over the managed policy, WHEN hardening.
    server.sh(
        "echo 'PasswordAuthentication yes' > /etc/ssh/sshd_config.d/00-override.conf"
    )
    result = server.startup("harden", "--execute")

    # THEN the conflict is named and the node keeps its policy.
    assert result.returncode != 0
    assert "overrides PasswordAuthentication" in result.stderr
    assert server.unchanged()


def test_lost_deploy_access_is_undone_at_once(server):
    # GIVEN a change that breaks only the deploy key, WHEN hardening.
    server.fault(LOSE_DEPLOY_KEY)
    result = server.startup("harden", "--execute")

    # THEN the operator's connection restores the node.
    assert result.returncode != 0
    assert "Deploy key login failed" in result.stderr
    assert "The previous state is active again" in result.stderr
    assert server.unchanged()


def test_node_recovers_alone_from_a_complete_lockout(server):
    # GIVEN a change after which nobody can log in, WHEN hardening.
    server.fault(LOSE_ALL_KEYS)
    result = server.startup("harden", "--execute", "--rollback-seconds", "60")

    # THEN the node restores every login without any connection to it.
    assert result.returncode != 0
    assert "Operator login failed" in result.stderr
    assert "The node restored its previous state" in result.stderr
    assert server.unchanged()


def test_unfinished_change_blocks_another_one(server):
    # GIVEN a rollback left pending by an interrupted run, WHEN hardening.
    server.sh("systemd-run --unit=startup-ssh-rollback --on-active=300 /bin/true")
    result = server.startup("harden", "--execute")

    # THEN the command waits for the node to settle.
    assert result.returncode != 0
    assert "earlier change is unfinished" in result.stderr
    assert server.unchanged()


def test_attached_project_cannot_change_the_shared_cluster(server):
    # GIVEN a project attached to somebody else's cluster, WHEN hardening.
    (server.project / "cluster.yml").write_text(
        "owner: example/owner\nmanaged: false\n"
    )
    result = server.startup("harden", "--execute")

    # THEN it is refused before any connection.
    assert result.returncode != 0
    assert "run it from example/owner" in result.stderr
    assert server.unchanged()


def fingerprint(path):
    return run("ssh-keygen", "-lf", path).stdout.split()[1]


def variables(server):
    return (server.project / "group_vars/all.yml").read_text()


def authorized(server):
    return server.sh("cat /root/.ssh/authorized_keys").stdout


def test_add_and_remove_a_key(server):
    # GIVEN another computer's public key, WHEN it is previewed.
    before = variables(server)
    key = server.files / "stranger.pub"
    preview = server.startup("add-key", key)

    # THEN nothing changes.
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert not server.works("stranger")
    assert variables(server) == before

    # WHEN it is added twice, THEN it logs in and is recorded exactly once.
    for _ in range(2):
        added = server.startup("add-key", key, "--execute")
        assert added.returncode == 0, added.stdout + added.stderr
    blob = key.read_text().split()[1]
    assert server.works("stranger")
    assert authorized(server).count(blob) == variables(server).count(blob) == 1
    assert "# kept comment" in variables(server)

    # WHEN it was used recently, THEN removing it is refused and it still works.
    refused = server.startup("remove-key", fingerprint(key), "--execute")
    assert refused.returncode != 0
    assert "this key logged in at" in refused.stderr
    assert server.works("stranger")
    listed = server.startup("keys")
    assert fingerprint(key) in listed.stdout

    # WHEN the owner overrides that, THEN only this key is gone.
    options = ("--unused-hours", "0", "--execute")
    removed = server.startup("remove-key", fingerprint(key), *options)
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not server.works("stranger")
    assert server.works("operator")
    assert server.works("deploy")
    assert variables(server) == before


def test_private_and_unsupported_keys_are_refused(server):
    # GIVEN a private key file, WHEN adding it, THEN its content is not used.
    private = server.startup("add-key", server.files / "stranger", "--execute")
    assert private.returncode != 0
    assert "never a private key" in private.stderr

    # GIVEN a server without hybrid login keys, WHEN rotating to one.
    options = ("--type", "hybrid", "--runner-confirmed", "--execute")
    hybrid = server.startup("rotate-ci", *options)

    # THEN the command explains it and keeps the working key.
    assert hybrid.returncode != 0
    assert "needs OpenSSH 10.6" in hybrid.stderr
    assert server.unchanged()
    assert (
        run("git", "status", "--porcelain", cwd=server.project).stdout.count("M ") == 0
    )


def test_removing_the_only_operator_key_is_undone(server):
    # GIVEN the key this computer logs in with, WHEN removing it.
    own = fingerprint(server.files / "operator.pub")
    options = ("--unused-hours", "0", "--rollback-seconds", "60", "--execute")
    result = server.startup("remove-key", own, *options)

    # THEN the server restores it without help and the project stays unchanged.
    assert result.returncode != 0
    assert "Operator login failed" in result.stderr
    assert "The node restored its previous state" in result.stderr
    assert server.works("operator")
    assert "operator-key" in variables(server)


def rotated_key(server):
    """The vaulted deploy key as a file, read through the public CLI."""
    content = run(
        *(sys.executable, "-m", "cli.startup", "secrets", "get-file"),
        *("--file", "ci_ssh_key"),
        cwd=server.project,
        env=server.env,
    ).stdout
    path = server.files / "rotated"
    path.write_text(content)
    path.chmod(0o600)
    return path


def test_rotate_ci_key_and_remove_the_previous_one(server):
    # GIVEN a committed deploy key, WHEN it is rotated.
    old = fingerprint(server.files / "deploy.pub")
    result = server.startup("rotate-ci", "--execute")

    # THEN the vault holds a working new key and the old one stays valid.
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PRIVATE KEY" not in result.stdout + result.stderr
    new = rotated_key(server)
    assert server.works(new.name)
    assert server.works("deploy")
    assert new.read_text() != (server.files / "deploy").read_text()
    assert variables(server).count("ssh-ed25519 ") == 3

    # WHEN rotating again before committing, THEN it is refused.
    again = server.startup("rotate-ci", "--execute")
    assert again.returncode != 0
    assert "uncommitted changes" in again.stderr

    # WHEN the old key is removed, THEN only the new deploy key logs in.
    options = ("--unused-hours", "0", "--execute")
    removed = server.startup("remove-key", old, *options)
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert server.works(new.name)
    assert not server.works("deploy")
    current = server.startup("remove-key", fingerprint(new), *options)
    assert "This is the current deploy key" in current.stderr


@pytest.mark.parametrize("server", ["openssh-10.6"], indirect=True)
def test_hybrid_deploy_key_on_openssh_10_6(server):
    # GIVEN OpenSSH 10.6 on the server and this computer.
    status = server.startup("status")
    assert "server and this computer ready" in status.stdout, status.stderr

    # WHEN the runner is not confirmed, THEN the rotation is refused.
    refused = server.startup("rotate-ci", "--type", "hybrid", "--execute")
    assert "--runner-confirmed" in refused.stderr

    # WHEN it is confirmed, THEN the vaulted hybrid key logs in on its own and
    # stays out of the list that is uploaded to the provider.
    options = ("--type", "hybrid", "--runner-confirmed", "--execute")
    result = server.startup("rotate-ci", *options)
    assert result.returncode == 0, result.stdout + result.stderr
    key = rotated_key(server)
    login = server.sh(
        f"ssh -vF /dev/null -oBatchMode=yes -oIdentitiesOnly=yes -i {key} "
        "-oStrictHostKeyChecking=accept-new -oPubkeyAcceptedAlgorithms=ssh-mldsa44-ed25519 "
        "root@127.0.0.1 true"
    )
    assert "Authenticated to 127.0.0.1" in login.stderr
    assert "ssh-mldsa44-ed25519" in authorized(server)
    assert "mldsa" not in variables(server)

    # THEN the classical deploy key can be retired.
    old = fingerprint(server.files / "deploy.pub")
    removed = server.startup("remove-key", old, "--unused-hours", "0", "--execute")
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not server.works("deploy")


@pytest.mark.parametrize("command", ["status", "harden", "keys", "rotate-ci"])
def test_commands_explain_a_missing_project(tmp_path, command):
    # GIVEN a directory without a project, WHEN a command starts there.
    result = run(
        *(sys.executable, "-m", "cli.startup", "ssh", command),
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(SOURCE)},
        check=False,
    )

    # THEN it names the missing directory instead of failing later.
    assert result.returncode == 2
    assert "Directory 'deployment' does not exist" in result.stderr
