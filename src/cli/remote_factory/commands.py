"""Private remote Factory commands."""

import click

from cli import wizard_output as ui
from cli.remote_factory import install as setup
from cli.remote_factory import transport


@click.group()
def remote():
    """Install or open a private test Hub on a dedicated k3s VM."""


def host_option(func):
    return click.option(
        "--host", required=True, help="Short Tailscale DNS name of the dedicated VM."
    )(func)


@remote.command()
@host_option
@click.option(
    "--dry-run", is_flag=True, help="Check the target without building or installing."
)
@click.option("--yes", is_flag=True, help="Confirm a synthetic-only installation.")
def install(host, dry_run, yes):
    """Install the pinned private Hub. Requires encrypted k3s and trusted root SSH."""
    ssh = transport.target(host)
    phase = setup.inspect_vm(ssh)
    ui.info(
        f"{host} · {phase} · Hub {setup.images.REVISION[:12]} · namespace factory-hub"
    )
    ui.info(
        "Synthetic data only. Job history can retain inputs. Never enter real tokens."
    )
    if dry_run:
        ui.info("Dry run complete. No changes made.")
        return
    if not yes and phase != "ready":
        click.confirm(
            "Install private Hub services and persistent storage on this VM?",
            abort=True,
        )
    setup.install(ssh, phase)
    ui.info(f"startup factory remote open --host {host}")


@remote.command()
@host_option
@click.option(
    "--browser",
    is_flag=True,
    help="Also verify the signed-in board with a temporary headless browser.",
)
def status(host, browser):
    """Check readiness and authenticated Hub access."""
    ssh = transport.target(host)
    if setup.inspect_vm(ssh, allow_runners=True) != "ready":
        raise click.ClickException(
            "No completed installation of this Hub revision. Run remote install --dry-run."
        )
    setup.verify(ssh)
    if browser:
        from cli.remote_factory.browser import launch

        launch(ssh, check=True)
    ui.success("Private Hub ready. Synthetic test data only.")


@remote.command("open")
@host_option
def open_hub(host):
    """Open the pilot in an isolated browser over a loopback SSH tunnel."""
    from cli.remote_factory.browser import launch

    ssh = transport.target(host)
    if setup.inspect_vm(ssh, allow_runners=True) != "ready":
        raise click.ClickException("Install this Hub version before opening it.")
    ui.info("Synthetic data only. Job history can retain inputs.")
    launch(ssh)


@remote.command("up")
@click.option(
    "--deployment",
    type=click.Path(exists=True, file_okay=False),
    default="deployment",
    show_default=True,
)
@click.option(
    "--environment", type=click.Choice(["production", "staging"]), default="production"
)
@click.option(
    "--provision",
    is_flag=True,
    help="Also run the project's infrastructure play. May incur costs.",
)
@click.option(
    "--dry-run", is_flag=True, help="Check the local deployment declaration only."
)
@click.option("--yes", is_flag=True, help="Confirm the selected deployment phases.")
def bring_up(deployment, environment, provision, dry_run, yes):
    """Deploy the private Hub and verify the signed-in board."""
    from pathlib import Path

    from cli.remote_factory.up import up

    up(Path(deployment), environment, provision=provision, yes=yes, dry_run=dry_run)
