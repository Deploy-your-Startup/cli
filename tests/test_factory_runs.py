"""Public CLI against a loopback stand-in for the external Hub."""

import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

KEY = "test-only-ui-key"
RUNNING, WAITING, DONE = "aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"
STATIONS = {
    "result": {"kind": "script", "label": "Handoff", "number": 5},
    "specify": {
        "kind": "agent",
        "crew": "pair",
        "label": "Specify feature",
        "number": 1,
        "display": {"icon": "draft", "short": "Brief"},
        "outputs": {"ticket": {"type": "file"}},
    },
    "approval": {"kind": "human", "label": "Approval", "number": 2},
    "implement": {
        "kind": "agent",
        "label": "Implement",
        "number": 3,
        "inputs": ["specify.ticket"],
    },
    "verify": {"kind": "script", "label": "Check patch", "number": 4},
    "rework": {"kind": "script", "label": "Rework", "number": 6},
    "stop": {"kind": "script", "label": "Stop", "number": 7},
}


def order(key, state, stage, created, **more):
    return {
        "id": key,
        "project_id": "p1",
        "task": "Show holiday hours\x1b[31m\nwith details",
        "state": state,
        "stage": stage,
        "created": created,
        "provider_secret": "never-print-me",
        "configuration": {"flow": {"line_label": None, "stations": STATIONS}},
        **more,
    }


def step(stage, state="completed", outcome="pass", **more):
    return {
        "id": f"step-{stage}",
        "stage": stage,
        "state": state,
        "result": {"status": outcome, "summary": f"{stage} said so"},
        "started": 1000.0,
        "finished": 1060.0,
        **more,
    }


ORDERS = {
    DONE: order(DONE, "completed", "result", 3000, pr_url="https://example.com/pr/1"),
    RUNNING: order(RUNNING, "running", "implement", 2000, approved_sha="abc"),
    WAITING: order(
        WAITING,
        "needs_input",
        "approval",
        1000,
        human_request={
            "kind": "approval",
            "station": "approval",
            "summary": "Review plan",
        },
    ),
}
STEPS = {
    DONE: [step("specify"), step("implement"), step("verify"), step("result")],
    RUNNING: [
        step("specify"),
        step("implement", output_sha="first"),
        step("verify", outcome="failed"),
        step("rework"),
        step("implement", state="running", outcome=None),
    ],
    WAITING: [step("specify")],
}


@dataclass
class Client:
    """Runs the public command the way another tool would."""

    root: Path
    url: str
    asked: list

    def __call__(self, *args):
        home = self.root.parents[4]
        result = subprocess.run(
            [
                *(sys.executable, "-m", "cli.startup", "factory", "runs"),
                *("--instance", str(self.root), *args),
            ],
            cwd=home,
            env={
                **os.environ,
                "HOME": str(home),
                "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
            },
            text=True,
            capture_output=True,
            timeout=20,
            check=False,
        )
        output = result.stdout + result.stderr
        assert KEY not in output and "never-print-me" not in output
        assert "\x1b" not in output and "\\u001b" not in output
        return result


@pytest.fixture
def hub(tmp_path):
    """A Hub that answers only its own key, and records what it was asked."""
    root = tmp_path / ".local/share/startup/instances/test"
    (root / ".local/compose").mkdir(parents=True)
    (root / ".local/compose/native-ui-token").write_text(KEY + "\n")
    asked = []

    class Gateway(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            action = self.path.rsplit("/", 1)[-1]
            asked.append((action, json.loads(body["payload"])))
            allowed = self.headers["Authorization"] == f"Bearer {KEY}"
            self.send_response(200 if allowed else 401)
            self.end_headers()
            self.wfile.write(json.dumps(self.answer(*asked[-1])).encode())

        def answer(self, action, payload):
            if action == "state":
                projects = [{"id": "p1", "name": "corner-cafe"}]
                return {"data": {"projects": projects, "runs": list(ORDERS.values())}}
            assert action == "run"
            key = payload["run_id"]
            if key not in ORDERS:
                return {"error": {"status": 404, "detail": "Not Found"}}
            return {"data": {"run": ORDERS[key], "steps": STEPS[key]}}

    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
        (root / ".local/ui-port").write_text(str(server.server_port))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield Client(root, f"http://127.0.0.1:{server.server_port}", asked)
        server.shutdown()


def test_orders_waiting_for_a_person_come_first(hub):
    # WHEN another tool lists the orders of a Hub
    data = json.loads(hub("list", "--json").stdout)

    # THEN waiting work leads, active work follows, and each links into the Hub
    assert data["schemaVersion"] == 1
    assert [run["id"] for run in data["runs"]] == [WAITING, RUNNING, DONE]
    waiting, running, done = data["runs"]
    assert waiting["status"] == "waiting"
    assert waiting["request"] == {
        "kind": "approval",
        "station": "approval",
        "summary": "Review plan",
    }
    assert running["project"] == "corner-cafe"
    assert running["stationLabel"] == "Implement" and not running["isReady"]
    assert running["title"] == "Show holiday hours [31m"
    assert running["url"] == f"{hub.url}/?run={RUNNING}"
    assert done["isReady"]
    # AND the Hub was asked once, in the mode that skips every Git remote
    assert hub.asked == [("state", {"initial": True, "compact": True})]


def test_the_list_is_readable_and_limited(hub):
    lines = hub("list", "--limit", "1").stdout.splitlines()
    assert len(lines) == 1 and WAITING in lines[0] and "corner-cafe" in lines[0]


def test_an_order_shows_its_stations_and_visits(hub):
    # GIVEN an order whose first check failed and that is being built again
    run = json.loads(hub("show", RUNNING, "--json").stdout)["run"]

    # THEN the lamps follow the current round and end stations are left out
    assert {s["id"]: s["status"] for s in run["stations"]} == {
        "specify": "passed",
        "approval": "passed",
        "implement": "running",
        "verify": "previous",
        "result": "pending",
        "rework": "passed",
    }
    assert [s["id"] for s in run["stations"]][:3] == [
        "specify",
        "approval",
        "implement",
    ]
    brief = run["stations"][0]
    assert (brief["name"], brief["crew"], brief["icon"]) == ("Brief", "pair", "draft")

    # AND each visit says what went in, what happened and what came out
    first, second = (v for v in run["visits"] if v["station"] == "implement")
    assert (first["round"], first["status"]) == (1, "passed")
    assert first["inputs"] == ["specify.ticket"]
    assert first["outputRevision"] == "first"
    assert first["summary"] == "implement said so"
    assert (second["round"], second["status"]) == (2, "running")
    assert run["visits"][0]["outputs"] == ["ticket"]


def test_a_waiting_and_a_finished_order_read_as_such(hub):
    waiting = json.loads(hub("show", WAITING, "--json").stdout)["run"]
    lamps = {s["id"]: s["status"] for s in waiting["stations"]}
    assert lamps["approval"] == "waiting" and lamps["implement"] == "pending"
    assert "Waiting for you: Review plan" in hub("show", WAITING).stdout
    done = json.loads(hub("show", DONE, "--json").stdout)["run"]
    assert done["pullRequest"] == "https://example.com/pr/1" and done["isReady"]


def test_problems_are_named_without_a_traceback(hub):
    unknown = hub("show", "d" * 12)
    assert unknown.returncode == 1 and "no such order" in unknown.stderr
    assert "order ID" in hub("show", "../state").stderr

    token = hub.root / ".local/compose/native-ui-token"
    token.write_text("outdated")
    refused = hub("list")
    assert refused.returncode == 1 and "Cannot read the local Hub" in refused.stderr

    # An instance without a key was never set up: say so and reserve no port
    token.unlink()
    (hub.root / ".local/ui-port").unlink()
    missing = hub("list")
    assert missing.returncode == 1 and "startup factory onboard" in missing.stderr
    assert not (hub.root / ".local/ui-port").exists()
