"""Provision an application Inference Token and persist its one-time key."""

import hashlib
import os
import re
import stat
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import click
import httpx
import yaml

from cli.ansible_commands import resolve_vault_password
from cli.kube_access import access_lock
from cli.vault.fields import extract_vault_block, normalize_vault_block
from cli.vault.process import VaultError, decrypt, encrypt_inline

TOKEN_FIELD = "backend_hetzner_inference_token"
ID_FIELD = "backend_hetzner_inference_token_id"
API_URL = "https://api.hetzner.com/v1"


def parse_cost_cap(value: str) -> str:
    """Validate a monthly EUR amount and format it for the provider."""
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,2})?", value):
        raise click.BadParameter("Enter an amount in EUR with up to two decimals.")
    amount = Decimal(value)
    if not Decimal(1) <= amount <= Decimal(20_000):
        raise click.BadParameter("Enter an amount from 1.00 to 20000.00 EUR.")
    return f"{amount:.2f}"


def _request(
    client: httpx.Client, method: str, path: str, **kwargs: Any
) -> dict[str, Any]:
    try:
        response = client.request(method, path, **kwargs)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as error:
        raise click.ClickException(
            f"Hetzner rejected {method} {path} (HTTP {error.response.status_code})."
        ) from None
    except (httpx.RequestError, ValueError):
        raise click.ClickException(
            f"Could not confirm {method} {path} with Hetzner. Run setup again to check its state."
        ) from None
    if not isinstance(data, dict):
        raise click.ClickException("Unexpected response from the Hetzner API.")
    return data


def _vault_record(content: str, password: str) -> tuple[int, str] | None:
    mapping = yaml.load(content, Loader=yaml.BaseLoader)
    if not isinstance(mapping, dict) and mapping is not None:
        raise click.ClickException("The environment Vault file must be a YAML mapping.")
    if not mapping or mapping.keys().isdisjoint({TOKEN_FIELD, ID_FIELD}):
        return None
    blocks = [extract_vault_block(content, name) for name in (ID_FIELD, TOKEN_FIELD)]
    if not all(blocks):
        raise click.ClickException(
            "The Vault must contain both encrypted Inference fields."
        )
    token_id, key = (decrypt(block, password).decode() for block in blocks)
    return _token_id(token_id), _token_key(key)


def _token_id(value: object) -> int:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value):
        return int(value)
    raise click.ClickException("Invalid Inference Token ID.")


def _token_key(value: object) -> str:
    if isinstance(value, str) and re.fullmatch(r"hit_[A-Za-z0-9_-]+", value):
        return value
    raise click.ClickException("Invalid Inference Token key.")


def _create_token(client: httpx.Client, name: str, cost_cap: str) -> tuple[int, str]:
    matches = _request(client, "GET", "inference_tokens", params={"name": name}).get(
        "inference_tokens"
    )
    if isinstance(matches, list) and matches:
        token_id = _token_id(matches[0].get("id"))
        raise click.ClickException(
            f"The token name is already in use by Inference Token {token_id}. "
            "Check Hetzner Console and the environment Vault."
        )
    if matches != []:
        raise click.ClickException("Could not verify that the token name is available.")
    result = _request(
        client,
        "POST",
        "inference_tokens",
        json={
            "name": name,
            "inference_token_type": "usgb",
            "cost_cap": {"net": cost_cap},
        },
    )
    token = result.get("inference_token")
    if not isinstance(token, dict):
        raise click.ClickException(
            "Hetzner did not return the created Inference Token."
        )
    return _token_id(token.get("id")), _token_key(result.get("key"))


def _ensure_cost_cap(
    client: httpx.Client, record: tuple[int, str], name: str, cost_cap: str
) -> None:
    token_id, key = record
    path = f"inference_tokens/{token_id}"
    token = _request(client, "GET", path).get("inference_token")
    if not isinstance(token, dict):
        raise click.ClickException("Hetzner did not return the saved Inference Token.")
    prefix = token.get("key_prefix")
    if (
        token.get("name") != name
        or not isinstance(prefix, str)
        or not prefix
        or not key.startswith(prefix)
    ):
        raise click.ClickException(
            f"Inference Token {token_id} does not match the Vault and name."
        )
    try:
        current_cap = Decimal(token["cost_cap"]["net"])
    except (KeyError, TypeError, InvalidOperation):
        raise click.ClickException(
            f"Inference Token {token_id} has no readable cost cap."
        ) from None
    if current_cap != Decimal(cost_cap):
        _request(client, "PUT", path, json={"cost_cap": {"net": cost_cap}})


def _save_record(
    path: Path, content: str, password: str, token_id: int, key: str
) -> None:
    try:
        fields = [
            normalize_vault_block(encrypt_inline(field, value, password))
            for field, value in ((TOKEN_FIELD, key), (ID_FIELD, str(token_id)))
        ]
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
            temp_path = Path(pending.name)
            try:
                pending.write((content + "\n\n" + "\n".join(fields)).encode())
                pending.flush()
                os.fchmod(pending.fileno(), stat.S_IMODE(path.stat().st_mode))
                os.fsync(pending.fileno())
                if path.read_bytes() != content.encode():
                    raise OSError("Vault changed during setup")
                os.replace(temp_path, path)
            finally:
                temp_path.unlink(missing_ok=True)
    except (OSError, VaultError):
        raise click.ClickException(
            f"Hetzner created Inference Token {token_id}, but the Vault write failed. "
            "Check the token in Hetzner Console before retrying."
        ) from None


def setup_inference(
    working_directory: Path,
    environment: str,
    name: str,
    cost_cap: str,
    *,
    dry_run: bool,
) -> None:
    """Create or update one named token for a deployment environment."""
    deployment = working_directory.resolve()
    vault_path = deployment / "group_vars" / f"{environment}.yml"
    if not vault_path.is_file():
        raise click.ClickException(f"Environment file does not exist: {vault_path}")
    if dry_run:
        click.echo(
            f"Plan: ensure {name} has a {cost_cap} EUR net monthly cap and store it in {vault_path}."
        )
        return
    password = resolve_vault_password(None, str(deployment))
    digest = hashlib.sha256(os.fsencode(vault_path)).hexdigest()
    lock_path = Path.home() / ".cache" / "startup" / f"inference-{digest}.lock"
    try:
        with access_lock(lock_path):
            token_id = _provision(
                deployment, vault_path, environment, name, cost_cap, password
            )
    except (OSError, VaultError, UnicodeError, yaml.YAMLError):
        raise click.ClickException(
            "Could not read the environment's Ansible Vault configuration."
        ) from None
    click.echo(
        f"Inference Token {token_id} is stored in the Vault with a {cost_cap} EUR net monthly cap."
    )


def _provision(
    deployment: Path,
    vault_path: Path,
    environment: str,
    name: str,
    cost_cap: str,
    password: str,
) -> int:
    content = vault_path.read_bytes().decode()
    record = _vault_record(content, password)
    cloud_token = (
        decrypt((deployment / f"hcloud_token_{environment}").read_bytes(), password)
        .decode()
        .strip()
    )
    if not cloud_token:
        raise click.ClickException("The Hetzner Cloud API token is empty.")
    with httpx.Client(
        base_url=os.environ.get("HCLOUD_HETZNER_ENDPOINT", API_URL),
        headers={"Authorization": f"Bearer {cloud_token}"},
        timeout=20,
    ) as client:
        if record:
            _ensure_cost_cap(client, record, name, cost_cap)
            return record[0]
        token_id, key = _create_token(client, name, cost_cap)
        _save_record(vault_path, content, password, token_id, key)
        return token_id
