"""Describe Hub orders for readers outside the Hub, without provider or key data."""

import re
from datetime import UTC, datetime

SCHEMA_VERSION = 1
CREW = {"agent": "ai", "human": "human", "script": "machine"}
END_STATIONS = {"stop", "feedback"}
WAITING = {"needs_input", "awaiting_approval", "budget_paused"}
BUILD_ROLES = {"implement", "frontend", "verify", "review", "second_review", "check"}


def plain(value, limit: int) -> str:
    """One line of printable text. Orders and summaries are written by people and models."""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\s]+", " ", str(value or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def moment(value) -> str | None:
    return datetime.fromtimestamp(value, UTC).isoformat() if value else None


def status(run: dict) -> str:
    if run.get("human_request") or run["state"] in WAITING:
        return "waiting"
    return run["state"]


def request(run: dict) -> dict | None:
    """What a person has to do before this order continues."""
    asked = run.get("human_request")
    if asked:
        return {
            "kind": asked.get("kind", "questions"),
            "station": asked.get("station") or run.get("stage"),
            "summary": plain(asked.get("summary"), 400),
        }
    if run["state"] in WAITING:
        kind = "budget" if run["state"] == "budget_paused" else "questions"
        return {"kind": kind, "station": run.get("stage"), "summary": ""}
    return None


def is_ready(run: dict) -> bool:
    """A completed order counts as a result only after its delivery was decided."""
    if run["state"] != "completed":
        return False
    flow = run["configuration"]["flow"]
    decision = run.get("release_decision")
    if decision:
        return decision.get("target") not in ("integration", "stop")
    return not (
        flow.get("routing") or flow.get("release_check") or run.get("workflow_route")
    )


def summary(run: dict, names: dict[str, str], hub: str) -> dict:
    flow = run["configuration"]["flow"]
    stage = flow["stations"].get(run.get("stage")) or {}
    return {
        "id": run["id"],
        "project": names.get(run.get("project_id"), ""),
        "line": plain(flow.get("line_label") or "Standard line", 80),
        "title": plain((run.get("task") or "").strip().split("\n")[0], 160),
        "status": status(run),
        "station": run.get("stage"),
        "stationLabel": plain(stage.get("label") or run.get("stage"), 80),
        "createdAt": moment(run.get("created")),
        "request": request(run),
        "isReady": is_ready(run),
        "url": f"{hub}/?run={run['id']}",
    }


def stopped_at(run: dict, steps: list[dict]) -> str | None:
    """The station whose work ended the order, not the end station it was sent to."""
    if run["state"] != "stopped":
        return None
    if run.get("stage") not in END_STATIONS:
        return run.get("stage")
    work = [step for step in steps if step["stage"] not in END_STATIONS]
    return work[-1]["stage"] if work else run.get("stage")


def step_status(step: dict) -> str:
    outcome = (step.get("result") or {}).get("status")
    if step["state"] == "failed" or outcome == "failed":
        return "failed"
    if outcome == "revise":
        return "findings"
    if step["state"] == "cancelled" or outcome == "reject":
        return "stopped"
    if step["state"] == "completed":
        return "passed"
    return step["state"] if step["state"] in ("queued", "running") else "pending"


def station_status(key: str, run: dict, steps: list[dict]) -> str:
    """The same meaning as the lamps of Factory Hub (static/run-status.js there)."""
    flow = run["configuration"]["flow"]
    stations = flow["stations"]

    def role(name):
        return (stations.get(name) or {}).get("role") or name

    if (request(run) or {}).get("station") == key:
        return "waiting"
    if key == stopped_at(run, steps):
        return "stopped"
    if run.get("stage") == key and run["state"] in ("queued", "running"):
        return run["state"]
    visits = [index for index, step in enumerate(steps) if step["stage"] == key]
    if not visits:
        approved = role(key) == "approval" and run.get("approved_sha")
        return "passed" if approved else "pending"
    is_build = (
        stations[key].get("requires_approval")
        if flow.get("engine")
        else role(key) in BUILD_ROLES
    )
    reworks = [i for i, step in enumerate(steps) if role(step["stage"]) == "rework"]
    if is_build and reworks and visits[-1] < reworks[-1]:
        return "previous"
    return step_status(steps[visits[-1]])


def station(key: str, value: dict, run: dict, steps: list[dict]) -> dict:
    display = value.get("display") or {}
    return {
        "id": key,
        "role": value.get("role") or key,
        "label": plain(value.get("label") or key, 80),
        "name": plain(display.get("short") or value.get("label") or key, 40),
        "crew": value.get("crew") or CREW.get(value.get("kind"), "machine"),
        "icon": display.get("icon"),
        "status": station_status(key, run, steps),
    }


def visit(step: dict, number: int, stations: dict) -> dict:
    result = step.get("result") or {}
    value = stations.get(step["stage"]) or {}
    started, finished = step.get("started"), step.get("finished")
    return {
        "id": step["id"],
        "station": step["stage"],
        "round": number,
        "status": step_status(step),
        "startedAt": moment(started),
        "finishedAt": moment(finished),
        "model": plain((step.get("model_settings") or {}).get("model"), 80) or None,
        "summary": plain(result.get("summary"), 600),
        "inputs": [plain(name, 80) for name in value.get("inputs") or []],
        "inputRevision": step.get("input_sha"),
        "outputs": [plain(name, 80) for name in value.get("outputs") or {}],
        "outputRevision": step.get("output_sha"),
    }


def detail(data: dict, hub: str) -> dict:
    run, steps = data["run"], data["steps"]
    stations = run["configuration"]["flow"]["stations"]
    ordered = sorted(stations.items(), key=lambda item: item[1].get("number") or 0)
    rounds: dict[str, int] = {}
    visits = []
    for step in steps:
        rounds[step["stage"]] = rounds.get(step["stage"], 0) + 1
        visits.append(visit(step, rounds[step["stage"]], stations))
    return {
        # The Hub's answer for one order names its project by ID only.
        **{k: v for k, v in summary(run, {}, hub).items() if k != "project"},
        "error": plain(run.get("error"), 400) or None,
        "pullRequest": run.get("pr_url"),
        "stations": [
            station(key, value, run, steps)
            for key, value in ordered
            if (value.get("role") or key) not in END_STATIONS
        ],
        "visits": visits,
    }
