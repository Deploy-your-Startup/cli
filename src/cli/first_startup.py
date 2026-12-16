"""One guided entry point for the standard deployment and the full wizard."""

from dataclasses import dataclass
from pathlib import Path

import click
import yaml

from cli import wizard_output as ui
from cli.bootstrap_command import DOMAIN_NAME, PROJECT_NAME
from cli.factory_git import github_login


@dataclass(frozen=True)
class FirstStartup:
    domain: str | None
    name: str | None
    owner: str | None
    cap: str | None
    unattended: bool
    hub_only: bool
    token_stdin: bool
    konsoleh_dns: bool

    def validate(self) -> None:
        if self.hub_only and any(
            (
                self.domain,
                self.name,
                self.owner,
                self.cap,
                self.token_stdin,
                self.konsoleh_dns,
            )
        ):
            raise click.UsageError(
                "--hub-only cannot be combined with deployment options."
            )
        if self.unattended and not self.hub_only and not (self.domain and self.cap):
            raise click.UsageError(
                "--yes requires --base-domain and --max-monthly-cost or --hub-only."
            )
        if self.domain and not DOMAIN_NAME.fullmatch(self.domain):
            raise click.UsageError("Use a lowercase --base-domain without https://.")
        if self.name and not PROJECT_NAME.fullmatch(self.name):
            raise click.UsageError("Use a kebab-case --project-name.")
        if self.konsoleh_dns:
            from cli.hetzner.first_record import record_target

            record_target(self.domain or "")
        if self.cap:
            from cli.wizard.steps.cost import monthly_cost

            monthly_cost(self.cap)

    def start(self, ctx: click.Context, root: Path, url: str | None) -> None:
        from cli.factory_commands import registry_document
        from cli.startup import bootstrap

        if self.hub_only or (
            not self.domain and registry_document(root)[1]["projects"]
        ):
            return
        output = root / "projects/startups"
        if not url and not self.domain:
            ctx.invoke(bootstrap, output_dir=str(output))
            return
        domain = self.domain or ask_domain()
        if not domain:
            return
        if domain == "custom":
            ctx.invoke(bootstrap, output_dir=str(output))
            return
        name = self.name or domain.split(".")[0]
        if not PROJECT_NAME.fullmatch(name):
            name = "my-startup"
        owner = self.owner or github_login()
        if not owner and not self.unattended:
            from cli.github_transport import connect

            connect(unattended=False)
            owner = github_login()
        if not owner:
            raise click.ClickException(
                "Sign in with gh auth login and repeat onboarding."
            )
        self.deploy(ctx, output, domain, name, owner)
        ui.success(f"Live application health: https://{domain}/api/health")
        if url:
            ui.success(f"Open {url} to start work on {name}.")

    def deploy(self, ctx, output, domain, name, owner):
        from cli.factory_commands import check_registration, register_project
        from cli.startup import bootstrap
        from cli.verification import verify_project
        from cli.wizard.base import is_pushed

        check_registration(output, name, owner)
        project = output / name
        if project.is_symlink() or output.resolve() != output:
            raise click.ClickException(
                "Use a local project directory without symlinks."
            )
        answers = project / ".copier-answers.yml"
        if project.exists() and not answers.exists() and any(project.iterdir()):
            raise click.ClickException(
                "Existing folder has no template record. Choose a different --project-name."
            )
        if answers.exists():
            saved = yaml.safe_load(answers.read_text())
            if not isinstance(saved, dict) or any(
                saved.get(k) != v
                for k, v in {
                    "github_username": owner,
                    "base_domain": domain,
                    "project_name": name,
                }.items()
            ):
                raise click.ClickException(
                    "Existing project has different deployment settings."
                )
        if answers.exists() and is_pushed(project):
            register_project(project)
        else:
            ctx.invoke(
                bootstrap,
                output_dir=str(output),
                project_name=name,
                github_username=owner,
                kind="fullstack",
                provider="hetzner",
                domain_owned=True,
                base_domain=domain,
                cheapest_available=True,
                max_monthly_cost=self.cap,
                without_auth=True,
                without_sentry=True,
                hetzner_token_stdin=self.token_stdin,
                assume_yes=self.unattended,
                verify_deployment=False,
                factory_defaults=True,
            )
        verify_project(project, timeout=900, konsoleh_dns=self.konsoleh_dns)


def ask_domain() -> str:
    ui.info(
        "First app: Django, FastAPI and Postgres on the cheapest available compatible Hetzner EU server. Review costs before provisioning."
    )
    while True:
        answer = (
            click.prompt(
                "Domain you own (custom for more choices, Enter to deploy later)",
                default="",
                show_default=False,
            )
            .strip()
            .lower()
        )
        if answer in {"", "custom"} or DOMAIN_NAME.fullmatch(answer):
            return answer
        ui.error("Enter a domain such as app.example.com.")
