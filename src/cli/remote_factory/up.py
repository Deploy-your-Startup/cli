"""Run a trusted private deployment using its existing role pin and vault."""

from pathlib import Path

import click
import yaml

from cli import ansible_commands as ansible
from cli import tailnet
from cli.cluster_commands import require_cluster_owner
from cli.remote_factory import install, transport


def deployment_host(directory: Path, environment: str) -> str:
    require_cluster_owner(directory, "factory remote up")
    if tailnet.resolve_network_mode(directory, environment) != "private":
        raise click.ClickException(
            "Require network_mode: private in deployment group_vars."
        )
    try:
        project = yaml.safe_load((directory / "factory-hub.yml").read_text())
    except (OSError, yaml.YAMLError, UnicodeError):
        raise click.ClickException("Missing or invalid factory-hub.yml.") from None
    if not isinstance(project, dict) or set(project) != {
        "dedicated",
        "host",
        "environment",
    }:
        raise click.ClickException(
            "Declare dedicated, host and environment in factory-hub.yml."
        )
    if project["dedicated"] is not True or project["environment"] != environment:
        raise click.ClickException(
            "Choose the declared environment of a dedicated cluster."
        )
    host = project["host"]
    if not isinstance(host, str):
        raise click.ClickException("Expected a short Tailscale host name.")
    transport.validate(host)
    if not (directory / "playbook.yml").is_file():
        raise click.ClickException("Missing deployment playbook.yml.")
    return host


def up(
    directory: Path, environment: str, *, provision: bool, yes: bool, dry_run: bool
) -> None:
    directory = directory.resolve()
    host = deployment_host(directory, environment)
    phase = "Provision infrastructure and deploy" if provision else "Deploy"
    click.echo(f"{phase} private Factory Hub · {host} · {environment}")
    if dry_run:
        click.echo("Local plan only. No credentials, cloud or cluster checks.")
        return
    if not yes:
        if provision:
            click.echo(
                "Infrastructure may create billable resources or change an existing server."
            )
        click.confirm("Run this trusted deployment playbook?", abort=True)
    path = str(directory)
    password = ansible.resolve_vault_password(None, path)
    roles = ansible.setup_ansible(working_directory=path)
    if not (roles / "roles/factory-hub/tasks/main.yml").is_file():
        raise click.ClickException(
            "Update the deployment pin to a release with the factory-hub role."
        )
    if provision:
        ansible.run_infrastructure(
            password, environment, working_directory=path, refresh=False
        )
    ssh = transport.target(host)
    ansible.run_deploy(
        password,
        environment,
        "factory-hub",
        working_directory=path,
        refresh=False,
        extra_vars={"factory_hub_apply": True, "factory_hub_host": host},
    )
    if install.inspect_vm(ssh, allow_runners=True) != "ready":
        raise click.ClickException(
            "No ready Hub. Check the factory-hub tag and inventory."
        )
    install.verify(ssh)
    from cli.remote_factory.browser import launch

    launch(ssh, check=True)
    click.echo(
        f"Private Hub verified. Open with startup factory remote open --host {host}"
    )
