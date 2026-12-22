"""Read the orders of a local Factory Hub. Nothing here starts or changes one."""

import json
import re
from pathlib import Path

import click
import httpx

from cli import factory_app
from cli.factory_instance import instance_settings, select_root
from cli.factory_run_view import SCHEMA_VERSION, detail, summary

PRIMARY = Path.home() / ".local/share/startup/factory-app"
ACTIVE = ("waiting", "running", "queued")


class Hub:
    def __init__(self, root: Path):
        path = root / ".local/compose/native-ui-token"
        # Check first: reading the port of an unused instance would reserve one.
        if not path.is_file():
            raise click.ClickException(
                "No local Hub for this Factory. Run startup factory onboard."
            )
        self.key = path.read_text().strip()
        self.url = f"http://127.0.0.1:{instance_settings(root)[1]}"

    def read(self, action: str, payload: dict) -> dict:
        try:
            response = httpx.post(
                f"{self.url}/api/w/factory/jobs/run_wait_result/p/f/factory/{action}",
                headers={"Authorization": f"Bearer {self.key}"},
                json={"payload": json.dumps(payload)},
                trust_env=False,
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise click.ClickException(
                f"Cannot read the local Hub at {self.url}. Check that it is running."
            ) from exc
        if (result.get("error") or {}).get("status") == 404:
            raise click.ClickException("This Hub has no such order.")
        if not isinstance(result.get("data"), dict):
            raise click.ClickException("The local Hub could not answer.")
        return result["data"]

    def state(self) -> dict:
        # `initial` uses saved line views instead of asking every Git remote.
        return self.read("state", {"initial": True, "compact": True})


def hub_root(instance: Path | None) -> Path:
    from cli.factory_commands import factory_in_directory

    if instance:
        return instance.expanduser()
    portfolio = factory_in_directory(Path.cwd())
    if portfolio is None:
        return PRIMARY
    return select_root(
        portfolio, factory_app.running_checkout() or PRIMARY, upgrade=False
    )


def project_names(state: dict) -> dict[str, str]:
    return {project["id"]: project["name"] for project in state["projects"]}


@click.group()
@click.option(
    "--instance",
    type=click.Path(path_type=Path, exists=True, file_okay=False),
    help="Installed Hub folder. Defaults to the Hub of the current Factory.",
)
@click.pass_context
def runs(ctx, instance):
    """Read the orders of a local Hub and what happened at each station."""
    ctx.obj = instance


@runs.command("list")
@click.option("--limit", type=click.IntRange(1, 100), default=10, show_default=True)
@click.option("--json", "as_json", is_flag=True, help="Print JSON for other tools.")
@click.pass_obj
def list_runs(instance, limit, as_json):
    """List orders, the ones waiting for you first."""
    hub = Hub(hub_root(instance))
    state = hub.state()
    names = project_names(state)
    newest = sorted(state["runs"], key=lambda run: run["created"], reverse=True)
    orders = [summary(run, names, hub.url) for run in newest]
    # sort() is stable: within each group the newest order stays first.
    orders.sort(
        key=lambda run: (
            ACTIVE.index(run["status"]) if run["status"] in ACTIVE else len(ACTIVE)
        )
    )
    if as_json:
        click.echo(
            json.dumps(
                {
                    "schemaVersion": SCHEMA_VERSION,
                    "hub": hub.url,
                    "runs": orders[:limit],
                }
            )
        )
        return
    if not orders:
        click.echo("No orders yet.")
    for run in orders[:limit]:
        click.echo(
            f"{run['id']}  {run['status']:<9}  {run['stationLabel']}  "
            f"{run['project']}  {run['title']}"
        )


@runs.command()
@click.argument("run_id")
@click.option("--json", "as_json", is_flag=True, help="Print JSON for other tools.")
@click.pass_obj
def show(instance, run_id, as_json):
    """Show the stations and visits of one order."""
    if not re.fullmatch("[a-f0-9]{12}", run_id):
        raise click.ClickException("Use an order ID from startup factory runs list.")
    hub = Hub(hub_root(instance))
    data = hub.read("run", {"run_id": run_id})
    run = detail(data, hub.url)
    if as_json:
        click.echo(json.dumps({"schemaVersion": SCHEMA_VERSION, "run": run}))
        return
    click.echo(f"{run['title']}\n{run['status']}  {run['url']}\n")
    for item in run["stations"]:
        click.echo(f"{item['status']:<9}  {item['label']}")
    if run["request"]:
        click.echo(f"\nWaiting for you: {run['request']['summary']}")
    if run["error"]:
        click.echo(f"\n{run['error']}")
