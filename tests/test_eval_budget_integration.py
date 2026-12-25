"""Drive the real runner and budget hooks with an offline Promptfoo stand-in."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parents[1] / "evals"
FAKE = """
import os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import budget
probe = Path("calls")
probe.write_text(" ".join(sys.argv[1:]) + "\\n")
mode = os.environ["FIXTURE"]
controls = os.environ["EVAL_KIND"] == "controls"
for _ in range(budget.status()["count"]):
    budget.beforeEach({})
    with probe.open("a") as out:
        print("case", file=out)
    if mode == "lost":
        continue
    usage = {"total": 0 if controls else 110000, "assertions":{"total":40000,"numRequests":1}}
    row = {"tokenUsage":usage}
    if mode == "rate-limit":
        row["failureReason"] = 2
    if mode == "unknown":
        del usage["assertions"]
    budget.afterEach({"result":row,"test":{"assert":[{"type":"llm-rubric"}]}})
"""


@pytest.fixture
def runner(tmp_path):
    for name in ("run.py", "budget.py"):
        shutil.copy(EVALS / name, tmp_path)
    for name in ("judges", "suites"):
        shutil.copytree(EVALS / name, tmp_path / name)
    binary = tmp_path / "node_modules/.bin/promptfoo"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/usr/bin/env python3\n" + FAKE)
    binary.chmod(0o700)

    def invoke(options="", task="eval", mode="ok"):
        return subprocess.run(
            [sys.executable, "run.py", task, "resource-decisions", *options.split()],
            cwd=tmp_path,
            env={
                **os.environ,
                "FIXTURE": mode,
                "EVAL_TEMPLATE_AGENTS": str(tmp_path / "run.py"),
            },
            capture_output=True,
            text=True,
            check=False,
        )

    return invoke


@pytest.mark.parametrize(
    ("task", "options", "cases"),
    [
        ("eval", "", 1),
        ("eval", "--profile suite", 8),
        ("eval", "--profile release", 24),
        ("eval", "--profile matrix --agent claude --budget-tokens 20000000", 96),
        ("eval_controls", "", 9),
    ],
)
def test_preview_never_starts_promptfoo(runner, tmp_path, task, options, cases):
    result = runner(options, task)
    assert result.returncode == 0, result.stderr
    assert f"{cases} case" in result.stdout and "Preview only" in result.stdout
    assert not (tmp_path / "calls").exists()


@pytest.mark.parametrize(
    "options",
    [
        "--run --agent claude",
        "--run --budget-tokens 200000",
        "--run --agent codex --budget-tokens 159999",
        "--run --agent claude --budget-tokens 20000000 --profile matrix",
        "--run --agent codex --budget-tokens 500000 --repeat 3",
        "--ru --agent codex --budget-tokens 500000",
    ],
)
def test_reject_unsafe_run(runner, tmp_path, options):
    assert runner(options).returncode
    assert not (tmp_path / "calls").exists()


@pytest.mark.parametrize(
    ("mode", "reason"),
    [
        ("ok", "Insufficient remaining"),
        ("unknown", "Missing or invalid"),
        ("rate-limit", "Provider or evaluation error"),
        ("lost", "Incomplete evaluation"),
    ],
)
def test_no_second_call_after_stop(runner, tmp_path, mode, reason):
    result = runner(
        "--run --agent claude --profile suite --budget-tokens 300000", mode=mode
    )
    assert result.returncode and reason in result.stderr, result.stderr
    flags, *calls = (tmp_path / "calls").read_text().splitlines()
    assert "--max-concurrency 1" in flags and "^(claude-shipped)$" in flags
    assert calls == ["case"]


def test_controls_charge_judge_and_detect_overrun(runner, tmp_path):
    result = runner("--run --budget-tokens 30000", "eval_controls")
    assert result.returncode and "40,000/30,000" in result.stdout
    assert "exceeded" in result.stderr
    assert (tmp_path / "calls").read_text().splitlines()[1:] == ["case"]


def test_authorized_one_case(runner):
    result = runner("--run --agent claude --case 8 --budget-tokens 160000")
    assert result.returncode == 0, result.stderr
    assert "Completed 1/1. Reported tokens: 150,000/160,000" in result.stdout


def test_missing_hook_fails_closed(runner, tmp_path):
    config = tmp_path / "suites/resource-decisions/promptfooconfig.yaml"
    config.write_text(config.read_text().replace("afterEach", "missing"))
    assert runner("--run --agent codex --budget-tokens 160000").returncode
    assert not (tmp_path / "calls").exists()
