"""Public CLI against a loopback stand-in for the external Hub."""

import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def test_adapter_lifecycle(tmp_path):
    # GIVEN a local Hub with one active line and a private UI key
    root = tmp_path / ".local/share/startup/instances/test"
    key = root / ".local/compose/native-ui-token"
    key.parent.mkdir(parents=True)
    key.write_text("test-only-ui-key")
    line = "0123456789ab"
    path = tmp_path / "adapter.json"
    probes = []

    class Gateway(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path.endswith("/f/factory/state"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {"data": {"factories": [{"id": line, "name": "Demo"}]}}
                    ).encode()
                )
                return
            assert self.path == "/api/v1/conversations"
            assert set(body) == {"channel", "actor", "thread"}
            assert body["channel"] == "C" and body["actor"] == "U"
            probes.append(body["thread"])
            data, sig = self.headers["Authorization"].removeprefix("Bearer ").split(".")
            digest = hmac.new(
                key.read_bytes(),
                b"factory.channels.v1." + data.encode(),
                hashlib.sha256,
            ).digest()
            self.send_response(
                404 if base64.urlsafe_b64decode(sig + "=") == digest else 403
            )
            self.end_headers()
            self.wfile.write(b"{}")

    def cli(*args, answer=""):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "cli.startup",
                "factory",
                "channels",
                "--instance",
                str(root),
                *args,
            ],
            cwd=tmp_path,
            env={
                **os.environ,
                "HOME": str(tmp_path),
                "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
            },
            input=answer,
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        assert "test-only-ui-key" not in result.stdout + result.stderr
        return result

    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
        (root / ".local/ui-port").write_text(str(server.server_port))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            # WHEN the operator connects THEN only a scoped credential is saved
            assert line in cli("list").stdout
            args = [
                "connect",
                str(path),
                "--channel",
                "C",
                "--actor",
                "U",
                "--actor",
                "V",
                "--factory",
            ]
            assert cli(*args, "a" * 12).returncode and not path.exists()
            result = cli(*args, line)
            assert result.returncode == 0, result.stderr
            saved = path.read_bytes()
            assert path.stat().st_mode & 0o777 == 0o600
            assert b"test-only-ui-key" not in saved
            assert cli(*args, line).returncode
            assert cli("check", str(path)).returncode == 0
            # WHEN the Hub key changes THEN checking diagnoses 403 and renewal requires consent
            key.write_text("different-test-key")
            assert "403" in cli("check", str(path)).stderr
            assert cli("renew", str(path), answer="n\n").returncode
            assert path.read_bytes() == saved
            assert cli("renew", str(path), answer="y\n").returncode == 0
            current = json.loads(path.read_bytes())
            assert current["users"] == ["U", "V"] and current["channel"] == "C"
            assert current["capability"] != json.loads(saved)["capability"]
            assert cli("check", str(path)).returncode == 0
            assert len(set(probes)) == 5
            path.chmod(0o644)
            assert cli("check", str(path)).returncode
        finally:
            server.shutdown()
