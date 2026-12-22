"""Manage local Conversation API v1 clients without exporting the Hub key."""

import base64
import hmac
import json
import re
import secrets
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import click
import httpx

from cli.factory_instance import instance_settings


@click.group()
@click.option(
    "--instance",
    type=click.Path(path_type=Path, exists=True, file_okay=False),
    default=lambda: Path.home() / ".local/share/startup/factory-app",
)
@click.pass_context
def channels(ctx, instance):
    """Connect a trusted channel adapter to a local Hub."""
    ctx.obj = instance.expanduser()


def endpoint(root):
    return f"http://127.0.0.1:{instance_settings(root)[1]}"


def factories(root):
    url = endpoint(root)
    try:
        response = httpx.post(
            url + "/api/w/factory/jobs/run_wait_result/p/f/factory/state",
            headers={
                "X-Factory-Local": "1",
                "Origin": url,
                "Sec-Fetch-Site": "same-origin",
            },
            json={"payload": '{"initial":true,"compact":true}'},
            trust_env=False,
            timeout=90,
        )
        response.raise_for_status()
        return {f["id"]: f["name"] for f in response.json()["data"]["factories"]}
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        raise click.ClickException(
            "Cannot load active factories. Check the local Hub."
        ) from exc


@channels.command("list")
@click.pass_obj
def list_factories(root):
    """List active Factory IDs and names for channel setup."""
    for key, name in factories(root).items():
        click.echo(f"{key}  {name}")


def encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def issue(root, policy):
    try:
        key = (root / ".local/compose/native-ui-token").read_bytes().strip()
    except OSError as exc:
        raise click.ClickException("Cannot read the local Hub key.") from exc
    if not key:
        raise click.ClickException("Missing local Hub key.")
    data = encode(
        json.dumps(policy, separators=(",", ":"), ensure_ascii=False).encode()
    )
    signature = hmac.digest(key, b"factory.channels.v1." + data, "sha256")
    return (data + b"." + encode(signature)).decode()


def load(root, path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise click.ClickException("Use a private regular config file (chmod 600).")
        config = json.loads(path.read_text())
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]{43}", config["capability"]):
            raise ValueError
        data = config["capability"].split(".")[0]
        policy = json.loads(base64.urlsafe_b64decode(data + "==="))
        if (
            config["endpoint"] != endpoint(root)
            or config["channel"] != policy["channel"]
            or config["users"] != policy["actors"]
            or not isinstance(policy["expires"], int)
            or not 0 < policy["expires"] < 253402300799000
            or set(policy) != {"factory", "channel", "actors", "expires"}
        ):
            raise ValueError
        validate(policy["factory"], policy["channel"], policy["actors"])
        return config, policy
    except (
        AttributeError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OSError,
    ) as exc:
        raise click.ClickException("Invalid binding or wrong local Hub.") from exc


def validate(factory, channel, actors):
    if (
        not re.fullmatch("[a-f0-9]{12}", factory)
        or not isinstance(channel, str)
        or not 1 <= len(channel) <= 180
        or not channel.strip()
        or not isinstance(actors, list)
        or not actors
        or not all(isinstance(a, str) and a.strip() and len(a) <= 128 for a in actors)
    ):
        raise click.ClickException("Invalid Factory, channel or actor ID.")


def probe(root, config, policy):
    if policy["expires"] <= time.time() * 1000:
        raise click.ClickException(
            "Access expired. Run startup factory channels renew."
        )
    if policy["factory"] not in factories(root):
        raise click.ClickException("Factory is not active in this Hub.")
    try:
        response = httpx.post(
            endpoint(root) + "/api/v1/conversations",
            headers={"Authorization": "Bearer " + config["capability"]},
            json={
                "channel": config["channel"],
                "actor": config["users"][0],
                "thread": secrets.token_hex(24),
            },
            trust_env=False,
            timeout=95,
        )
    except httpx.HTTPError as exc:
        raise click.ClickException("Cannot reach the conversation API.") from exc
    # A fresh thread without start:true has no order. The gateway rejects bad tokens before lookup.
    if response.status_code == 403:
        raise click.ClickException(
            "Access denied (403). Verify the binding and run startup factory channels renew."
        )
    if response.status_code != 404 or response.content.strip() != b"{}":
        raise click.ClickException(
            f"Unexpected conversation response (HTTP {response.status_code})."
        )
    click.echo(
        f"Access verified until {datetime.fromtimestamp(policy['expires'] / 1000, UTC).isoformat()}."
    )


def save(root, path, policy, config, *, replace=False):
    config["capability"] = issue(root, policy)
    probe(root, config, policy)
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as out:
            temp = Path(out.name)
            out.write(json.dumps(config).encode() + b"\n")
            out.close()
            if replace:
                temp.replace(path)
            else:
                path.hardlink_to(temp)
    except OSError as exc:
        raise click.ClickException("Cannot save the private adapter config.") from exc
    click.echo("Saved. Start or restart the adapter to load this binding.")


config_file = click.argument("config", type=click.Path(path_type=Path, dir_okay=False))
duration = click.option(
    "--days", type=click.IntRange(1, 30), default=7, show_default=True
)


@channels.command()
@config_file
@click.option("--factory", required=True)
@click.option("--channel", required=True)
@click.option("--actor", multiple=True, required=True)
@duration
@click.pass_obj
def connect(root, config, factory, channel, actor, days):
    """Create CONFIG for a trusted adapter. Each actor may start and approve orders."""
    if config.exists() or config.is_symlink():
        raise click.ClickException(
            "Config already exists. Use renew for the same binding."
        )
    actors = list(actor)
    validate(factory, channel, actors)
    policy = {
        "factory": factory,
        "channel": channel,
        "actors": actors,
        "expires": int(time.time() * 1000) + days * 86400000,
    }
    save(
        root,
        config,
        policy,
        {"endpoint": endpoint(root), "channel": channel, "users": actors},
    )


@channels.command()
@config_file
@click.pass_obj
def check(root, config):
    """Verify CONFIG without starting an order."""
    probe(root, *load(root, config))


@channels.command()
@config_file
@duration
@click.pass_obj
def renew(root, config, days):
    """Reissue access after verifying the intended scope."""
    current, policy = load(root, config)
    if not hmac.compare_digest(issue(root, policy), current["capability"]):
        click.echo("The current Hub cannot authenticate this configuration.")
        click.confirm(
            "Authorize start and approval for "
            + json.dumps({k: policy[k] for k in ("factory", "channel", "actors")})
            + "?",
            abort=True,
        )
    policy["expires"] = int(time.time() * 1000) + days * 86400000
    save(root, config, policy, current, replace=True)
