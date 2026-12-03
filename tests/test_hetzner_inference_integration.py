import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, TypedDict

import pytest

from cli.vault.fields import get_inline_vault_value
from cli.vault.process import encrypt

PASSWORD = "fixture-vault-password"
CLOUD_KEY = "fixture-cloud-key"
INFERENCE_KEY = "hit_fixture_key"


class HetznerState(TypedDict):
    requests: list[tuple[str, str]]
    token: dict[str, Any] | None


@pytest.fixture
def inference_project(tmp_path):
    deployment = tmp_path / "deployment"
    vault = deployment / "group_vars" / "production.yml"
    vault.parent.mkdir(parents=True)
    vault.write_text("---\n# Preserve this comment\nexample: true\n")
    (deployment / "hcloud_token_production").write_bytes(encrypt(CLOUD_KEY, PASSWORD))
    state: HetznerState = {"requests": [], "token": None}

    class HetznerStandIn(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def reply(self, payload, status=200):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def handle_request(self):
            state["requests"].append((self.command, self.path))
            if self.headers.get("Authorization") != f"Bearer {CLOUD_KEY}":
                self.reply({"message": INFERENCE_KEY}, 403)
                return
            token = state["token"]
            if self.command == "GET" and "?" in self.path:
                self.reply({"inference_tokens": [token] if token else []})
            elif self.command == "GET":
                self.reply({"inference_token": token})
            else:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.command == "POST":
                    assert body.pop("inference_token_type") == "usgb"
                    token = state["token"] = {"id": 4042, "key_prefix": "hit_fixture"}
                assert token is not None
                token.update(body)
                self.reply(
                    {"inference_token": token, "key": INFERENCE_KEY}
                    if self.command == "POST"
                    else {"inference_token": token}
                )

        do_GET = do_POST = do_PUT = handle_request

    with ThreadingHTTPServer(("127.0.0.1", 0), HetznerStandIn) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def run(*extra, cost_cap="1.00", password=PASSWORD):
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cli.startup",
                    "hetzner",
                    "inference",
                    "setup",
                    "--working-directory",
                    str(deployment),
                    "--environment",
                    "production",
                    "--name",
                    "sample-app-production",
                    "--cost-cap",
                    cost_cap,
                    *extra,
                ],
                env={
                    **os.environ,
                    "STARTUP_VAULT_PASSWORD": password,
                    "HCLOUD_HETZNER_ENDPOINT": f"http://127.0.0.1:{server.server_port}/v1",
                },
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )

        try:
            yield run, vault, state
        finally:
            server.shutdown()
            worker.join()


def test_setup_saves_once_and_updates_the_budget_of_the_same_token(inference_project):
    # GIVEN a project's encrypted Cloud credential and a new Inference environment
    run, vault, state = inference_project
    original = vault.read_text()

    # WHEN setup is previewed, executed twice, then run with a different cap
    preview = run("--dry-run")
    assert preview.returncode == 0, preview.stderr
    assert vault.read_text() == original
    assert state["requests"] == []
    for cap in ("1.00", "1.00", "2.50"):
        result = run(cost_cap=cap)
        assert result.returncode == 0, result.stderr
        assert "4042" in result.stdout
        assert INFERENCE_KEY not in result.stdout + result.stderr
        assert CLOUD_KEY not in result.stdout + result.stderr

    # THEN a single key was created, encrypted, and reused
    assert [method for method, _ in state["requests"]] == [
        "GET",
        "POST",
        "GET",
        "GET",
        "PUT",
    ]
    assert state["token"] is not None
    assert state["token"]["cost_cap"] == {"net": "2.50"}
    assert vault.read_text().startswith(original)
    assert INFERENCE_KEY not in vault.read_text()
    assert (
        get_inline_vault_value(vault, "backend_hetzner_inference_token", PASSWORD)
        == INFERENCE_KEY
    )


def test_setup_rejects_bad_caps_and_unrecoverable_keys(inference_project):
    # GIVEN a token whose one-time key has not been saved in this checkout
    run, vault, state = inference_project
    original = vault.read_text()
    state["token"] = {"id": 4042, "cost_cap": {"net": "1.00"}}

    # WHEN setup is attempted with an invalid amount, wrong password, or used name
    assert run(cost_cap="0.99").returncode != 0
    assert run(password="incorrect").returncode != 0
    assert not state["requests"]
    result = run()

    # THEN setup stops without provisioning another token or rewriting the Vault
    assert result.returncode != 0
    assert "already in use" in result.stderr
    assert state["requests"] == [
        ("GET", "/v1/inference_tokens?name=sample-app-production")
    ]
    assert vault.read_text() == original
