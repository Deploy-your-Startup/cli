"""Add an unused subdomain in the owner's KonsoleH zone without changing delegation."""

import asyncio
import ipaddress
import re
import socket
from urllib.parse import urlsplit

import click

from cli.hetzner import config
from cli.hetzner.domain_check import SUFFIXES, normalize_domain
from cli.hetzner.robot import HetznerKonsoleHAutomation
from cli.playwright_errors import playwright_error


def record_target(domain: str) -> tuple[str, str]:
    parts = SUFFIXES(domain)
    label = parts.subdomain
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label):
        raise click.UsageError(
            "KonsoleH DNS needs a single subdomain such as app.example.com."
        )
    return normalize_domain(parts.top_domain_under_public_suffix), label


def ensure_record(domain: str, address: str) -> None:
    zone, label = record_target(domain)
    if not ipaddress.IPv4Address(address).is_global:
        raise click.ClickException("Expected a public Hetzner IPv4 address.")
    try:
        existing = {
            str(item[4][0])
            for item in socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)
        }
    except socket.gaierror as exc:
        if exc.errno != socket.EAI_NONAME:
            raise click.ClickException(
                "DNS lookup failed. Retry when DNS is available."
            ) from exc
    else:
        if existing == {address}:
            return
        raise click.ClickException("This host already resolves. No DNS changes made.")
    try:
        asyncio.run(add_record(zone, label, address))
    except playwright_error() as exc:
        raise click.ClickException(
            f"Check the DNS record for {domain} in KonsoleH before retrying."
        ) from exc


async def add_record(zone: str, label: str, address: str) -> None:
    async with HetznerKonsoleHAutomation() as browser:
        if not await browser.login():
            raise click.ClickException("Sign in to KonsoleH to add the record.")
        number = await browser._select_domain(zone)
        if not number:
            raise click.ClickException("The selected domain was not found in KonsoleH.")
        await browser.page.goto(
            config.konsoleh_dns_url(number), wait_until="networkidle"
        )
        async with browser.page.expect_popup() as popup:
            await browser.page.locator("#buttonEditZoneFile").click()
        page = await popup.value
        await page.wait_for_url("https://console.hetzner.com/**/records")
        await submit_record(page, zone, label, address)


async def submit_record(page, zone: str, label: str, address: str) -> None:
    submit = page.get_by_role("button", name="Hinzufügen", exact=True)
    form = submit.locator("xpath=ancestor::form[1]")
    await form.wait_for()
    body = await page.locator("body").inner_text()
    if (
        urlsplit(page.url).hostname != "console.hetzner.com"
        or zone not in body.splitlines()
    ):
        raise click.ClickException("Cannot verify the active DNS zone.")
    host = f"{label}.{zone}"
    if host in body.splitlines() or label in body.splitlines():
        raise click.ClickException(
            "A record for this host already exists. Review it in KonsoleH."
        )
    fields = form.locator("input")
    if (
        await fields.count() != 5
        or await fields.first.input_value() != "A"
        or "Wert" not in await form.inner_text()
    ):
        raise click.ClickException("Cannot verify the DNS editor. No changes made.")
    await fields.nth(1).fill(label)
    await fields.nth(2).fill(address)
    await fields.nth(3).fill("300")
    await submit.click(timeout=5000)
    await page.get_by_text(host, exact=True).first.wait_for(timeout=15000)
    click.echo(f"Added {host} A {address}. Waiting for public DNS.")
