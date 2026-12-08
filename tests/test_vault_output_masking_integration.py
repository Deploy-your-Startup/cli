"""GIVEN vaulted project variables, WHEN a deployment task without `no_log` prints
them, THEN the task gets the real value and the command output stays masked."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.vault_support import RealVault

SOURCE = Path(__file__).resolve().parents[1] / "src"
PASSWORD = "test-only-masking-password"
SECRET = "synthetic-database-secret"


def byos_project(tmp_path, *, fail):
    (tmp_path / ".shared-roles" / "roles").mkdir(parents=True)
    (tmp_path / "ansible.cfg").write_text("[defaults]\n")
    (tmp_path / "inventory.byos.yml").write_text(
        "all:\n  hosts:\n    localhost:\n      ansible_connection: local\n"
    )
    vault = RealVault(PASSWORD)
    (tmp_path / "ci_ssh_key").write_bytes(vault.encrypt("synthetic-boundary-key"))
    block = vault.encrypt(SECRET).decode().replace("\n", "\n  ").rstrip()
    (tmp_path / "group_vars").mkdir()
    (tmp_path / "group_vars" / "all.yml").write_text(
        f"database_password: !vault |\n  {block}\n"
    )
    received = tmp_path / "received.json"
    tasks = [
        {
            "ansible.builtin.copy": {
                "content": "{{ {'password': database_password} | to_json }}",
                "dest": str(received),
            }
        },
        {"ansible.builtin.debug": {"msg": "password={{ database_password }}"}},
        {
            "ansible.builtin.shell": "echo {{ database_password }}; echo {{ database_password }} >&2; exit "
            + ("1" if fail else "0")
        },
    ]
    (tmp_path / "playbook.yml").write_text(
        json.dumps([{"hosts": "all", "gather_facts": False, "tasks": tasks}])
    )
    return received


@pytest.mark.parametrize("fail", [False, True])
def test_deploy_masks_vaulted_values_in_task_output(tmp_path, fail):
    # GIVEN a project whose tasks print a vaulted variable and forgot `no_log`.
    received = byos_project(tmp_path, fail=fail)
    # WHEN the real CLI deploys with real Vault crypto and verbose task results.
    result = subprocess.run(
        [
            *(sys.executable, "-m", "cli.startup", "ansible", "deploy"),
            *("--environment", "production", "--no-refresh"),
            *("--working-directory", str(tmp_path)),
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTHONPATH": str(SOURCE),
            "STARTUP_DISABLE_KEYCHAIN_VAULT": "1",
            "STARTUP_VAULT_PASSWORD": PASSWORD,
            "ANSIBLE_VERBOSITY": "3",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    # THEN tasks used the real value, while neither it nor the password was printed.
    output = result.stdout + result.stderr
    assert (result.returncode != 0) is fail, output
    assert json.loads(received.read_text()) == {"password": SECRET}
    assert "password=$REDACTED$" in output
    assert SECRET not in output
    assert PASSWORD not in output
