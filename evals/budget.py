"""One outstanding Promptfoo case at a time, including its grading calls."""

import json
import os
from pathlib import Path


def ledger() -> Path:
    return Path(os.environ["EVAL_WORK"]) / "budget.json"


def initialize(limit: int, count: int, reserve: int) -> None:
    ledger().write_text(
        json.dumps(
            {
                "limit": limit,
                "count": count,
                "reserve": reserve,
                "completed": 0,
                "spent": 0,
                "stop": "",
            }
        )
    )


def status() -> dict:
    return json.loads(ledger().read_text())


def beforeEach(_context, _details=None):
    """Claim the next case. A missing afterEach must never permit another call."""
    state = status()
    if state["stop"]:
        raise RuntimeError(state["stop"])
    if state["completed"] >= state["count"]:
        raise RuntimeError("Case count exceeded the approved preview")
    if state["limit"] - state["spent"] < state["reserve"]:
        raise RuntimeError("Insufficient remaining token budget")
    ledger().with_suffix(".pending").touch(exist_ok=False)


def measured(result: dict, needs_agent: bool, grades: int) -> int:
    usage = result["tokenUsage"]
    agent = usage["total"]
    judge = usage.get("assertions") or {}
    grading = judge.get("total", 0)
    if any(type(n) is not int or n < 0 for n in (agent, grading)):
        raise ValueError("Invalid token usage")
    if needs_agent and not agent:
        raise ValueError("Missing agent token usage")
    if grades and (not grading or judge.get("numRequests", 0) < grades):
        raise ValueError("Incomplete judge token usage")
    return agent + grading


def afterEach(context, _details=None):
    """Record the stop reason before releasing the slot, even on the last row."""
    state = status()
    row = context["result"]
    state["completed"] += 1
    try:
        grades = sum(
            a["type"] in ("llm-rubric", "not-llm-rubric")
            for a in context["test"].get("assert", [])
        )
        tokens = measured(row, os.environ["EVAL_KIND"] == "agent", grades)
        state["spent"] += tokens
        state["reserve"] = max(state["reserve"], tokens)
    except (KeyError, ValueError, TypeError):
        state["stop"] = "Missing or invalid token usage"
    if row.get("failureReason") == 2 or (
        row.get("error") and not row.get("gradingResult")
    ):
        state["stop"] = "Provider or evaluation error"
    elif state["spent"] > state["limit"]:
        state["stop"] = "Token budget exceeded by the last case"
    elif (
        state["completed"] < state["count"]
        and state["limit"] - state["spent"] < state["reserve"]
    ):
        state["stop"] = "Insufficient remaining token budget"
    ledger().write_text(json.dumps(state))
    ledger().with_suffix(".pending").unlink()
