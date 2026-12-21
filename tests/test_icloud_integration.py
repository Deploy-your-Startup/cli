"""Real CLI and Vault with a stand-in for the signed macOS app."""

from tests.test_one_password_integration import startup
from tests.test_vault_handoff_integration import (
    ENTRY,
    PASSWORD,
    keychain_stand_in,
    vaulted_project,
)


def test_icloud_handoff(tmp_path):
    # GIVEN a local vault and two Macs sharing only the signed app's store.
    env, local = keychain_stand_in(tmp_path)
    env.update(HOME=str(tmp_path), STARTUP_CONFIG_HOME=str(tmp_path / "config"))
    env.pop("STARTUP_VAULT_BACKEND", None)
    vaulted_project(tmp_path)
    project = tmp_path / "demo-app"
    helper = tmp_path / "Applications/StartupVault.app/Contents/MacOS/StartupVault"
    helper.parent.mkdir(parents=True)
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    helper.write_text("""#!/bin/sh
[ "$#" = 2 ] && [ "$2" = VAULT_PASSWORD_DEMO_APP ] || exit 1
item="$HOME/cloud/$2"
case "$1" in
write) cat > "$item" ;;
read) [ -f "$item" ] || exit 44
cat "$item" ;;
*) exit 1 ;;
esac
""")
    helper.chmod(0o700)

    def copy(source, target):
        result = startup(
            env, project, "secrets", "copy-password", "--from", source, "--to", target
        )
        assert PASSWORD not in result.stdout + result.stderr
        return result

    # WHEN the source is stale, THEN nothing is uploaded.
    (local / ENTRY).write_text("wrong")
    assert copy("keychain", "icloud").returncode
    assert not (cloud / ENTRY).exists()
    # WHEN copied from the original Mac, THEN the source survives.
    (local / ENTRY).write_text(PASSWORD)
    result = copy("keychain", "icloud")
    assert result.returncode == 0, result.stderr
    assert (local / ENTRY).read_text() == (cloud / ENTRY).read_text() == PASSWORD
    # WHEN a second Mac imports the entry, THEN it can use the local backend.
    (local / ENTRY).unlink()
    assert copy("icloud", "keychain").returncode == 0
    assert (local / ENTRY).read_text() == PASSWORD
    assert (
        startup(env, project, "config", "set", "vault-backend", "icloud").returncode
        == 0
    )
    assert "icloud" in startup(env, project, "config", "show").stdout
    (cloud / ENTRY).unlink()
    assert "missing from iCloud" in copy("icloud", "keychain").stderr
    assert (local / ENTRY).read_text() == PASSWORD
    helper.write_text("#!/bin/sh\ncat >&2\nexit 1\n")
    assert copy("keychain", "icloud").returncode
    helper.unlink()
    assert "StartupVault.app" in copy("icloud", "keychain").stderr
