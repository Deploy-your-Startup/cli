"""Build the bundled macOS keychain app with the owner's signing team."""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import click


def install_icloud(team: str) -> None:
    if not re.fullmatch("[A-Z0-9]{10}", team):
        raise click.UsageError("Provide a ten-character Apple development team ID.")
    if sys.platform != "darwin" or not shutil.which("xcodebuild"):
        raise click.ClickException(
            "Install Xcode on macOS and sign in to your Apple development team."
        )
    target = Path.home() / "Applications/StartupVault.app"
    if target.exists() or target.is_symlink():
        raise click.ClickException(
            f"{target} already exists. Move it aside before rebuilding."
        )
    source = Path(__file__).with_name("icloud_app")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "app"
            shutil.copytree(source, project)
            subprocess.run(
                [
                    "/usr/bin/xcodebuild",
                    "-project",
                    "StartupVault.xcodeproj",
                    "-scheme",
                    "StartupVault",
                    "-configuration",
                    "Release",
                    "-derivedDataPath",
                    tmp,
                    "-allowProvisioningUpdates",
                    "-allowProvisioningDeviceRegistration",
                    f"DEVELOPMENT_TEAM={team}",
                    "CODE_SIGN_IDENTITY=Apple Development",
                    "build",
                ],
                cwd=project,
                check=True,
            )
            built = Path(tmp) / "Build/Products/Release/StartupVault.app"
            subprocess.run(
                ["/usr/bin/codesign", "--verify", "--strict", str(built)], check=True
            )
            target.parent.mkdir(exist_ok=True)
            shutil.copytree(built, target, symlinks=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise click.ClickException(
            "Could not install StartupVault. Check Xcode signing and provisioning."
        ) from exc
    click.echo(f"Installed {target}. Use the same team ID on your other Mac.")
