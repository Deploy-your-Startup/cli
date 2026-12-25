"""Short-lived loopback access. Never put the Hub key in a URL or command."""

import os
import select
import socket
import subprocess
from contextlib import contextmanager

import click

from cli import browser_runtime
from cli.remote_factory.install import K
from cli.remote_factory.transport import run


@contextmanager
def tunnel(ssh):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [
        ssh[0],
        "-F",
        "/dev/null",
        "-o",
        "ClearAllForwardings=no",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=20",
        "-o",
        "ServerAliveCountMax=3",
        "-L",
        f"127.0.0.1:{port}:127.0.0.1:{port}",
        *ssh[1:],
        f"{K} port-forward --address 127.0.0.1 svc/ui {port}:8787",
    ]
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            if (
                not proc.stdout
                or not select.select([proc.stdout], [], [], 25)[0]
                or not proc.stdout.readline().startswith(b"Forwarding from")
            ):
                raise click.ClickException("Could not start the private Hub tunnel.")
            yield f"http://127.0.0.1:{port}/", proc
        finally:
            proc.terminate()


def launch(ssh, *, check=False):
    if os.getenv("DEBUG") or os.getenv("PWDEBUG"):
        raise click.ClickException(
            "Disable browser debug logging before opening the Hub."
        )
    from playwright.sync_api import Error, sync_playwright

    try:
        with tunnel(ssh) as (url, proc), sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=check, **browser_runtime.launch_options(pw.chromium)
            )
            page = browser.new_page(no_viewport=True)
            page.goto(url, wait_until="domcontentloaded")
            page.locator("#auth-token").wait_for(timeout=15000)
            if page.url != url or proc.poll() is not None:
                raise click.ClickException(
                    "Unexpected Hub address or closed SSH tunnel."
                )
            key = run(ssh, f"{K} exec deploy/windmill -- cat /admin/native-ui-token")
            page.locator("#auth-token").fill(key.decode().strip())
            page.locator("#auth-form button").click()
            page.locator("main:not([hidden])").wait_for(timeout=30000)
            if check:
                browser.close()
                return
            click.echo("Private Hub open. Close the browser tab to stop the tunnel.")
            while not page.is_closed() and proc.poll() is None:
                try:
                    page.wait_for_timeout(500)
                except Error:
                    if not page.is_closed():
                        raise
    except (Error, OSError, UnicodeError):
        raise click.ClickException(
            "Could not open the private Hub. Check the browser and remote status."
        ) from None
