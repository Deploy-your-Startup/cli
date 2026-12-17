"""Plan a bounded evaluation. Only a separately authorized run starts Promptfoo."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import budget
import yaml

ROOT = Path(__file__).resolve().parent
PROFILES = ("smoke", "suite", "release", "matrix")
AGENTS = ("codex", "claude")


def parse():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("task", choices=("eval", "eval_controls"))
    parser.add_argument(
        "suite",
        choices=[
            p.parent.name for p in (ROOT / "suites").glob("*/promptfooconfig.yaml")
        ],
    )
    parser.add_argument("--agent", choices=AGENTS)
    parser.add_argument("--judge", choices=AGENTS, default="codex")
    parser.add_argument("--profile", choices=PROFILES, default="smoke")
    parser.add_argument("--case", type=int)
    parser.add_argument("--budget-tokens", type=int)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--confirm-matrix", action="store_true")
    args = parser.parse_args()
    controls = args.task == "eval_controls"
    if controls and (args.agent or args.profile != "smoke" or args.case):
        parser.error("Controls accept only --judge, --budget-tokens and --run")
    if args.run and not controls and not args.agent:
        parser.error("Select one --agent for a live run")
    if args.run and (not args.budget_tokens or args.budget_tokens < 1):
        parser.error("Live runs require a positive --budget-tokens")
    if args.run and args.profile == "matrix" and not args.confirm_matrix:
        parser.error(
            "Full matrix requires a separate owner request and --confirm-matrix"
        )
    if args.confirm_matrix and args.profile != "matrix":
        parser.error("--confirm-matrix is only for the matrix profile")
    if args.case is not None and (controls or args.profile != "smoke"):
        parser.error("--case selects a single smoke case")
    return args


def checked_config(path):
    config = yaml.safe_load(path.read_text())
    for name in ("beforeEach", "afterEach"):
        if config.get("extensions", []).count(f"file://../../budget.py:{name}") != 1:
            sys.exit("Missing or duplicate budget hook")
    options = config["evaluateOptions"]
    if options["maxConcurrency"] != 1 or options["timeoutMs"] <= 0:
        sys.exit("Budget tracking requires serial cases with a timeout")
    return config


def plan(args):
    suite = ROOT / "suites" / args.suite
    judge = yaml.safe_load((ROOT / "judges" / f"{args.judge}.yaml").read_text())
    print(f"Judge: {judge['config']['model']}")
    if args.task == "eval_controls":
        path = suite / "judge-controls.yaml"
        return path, [], len(checked_config(path)["tests"]), 30_000
    path = suite / "promptfooconfig.yaml"
    tests = yaml.safe_load((suite / "tests.yaml").read_text())
    agent = args.agent or "codex"
    variants = ["shipped"]
    if args.profile == "matrix":
        variants += ["without", "faulty", "template"]
    labels = [f"{agent}-{variant}" for variant in variants]
    config = checked_config(path)
    if config["tests"] != "file://tests.yaml":
        sys.exit("Unknown test source")
    providers = config["providers"]
    selected = [p for p in providers if p["label"] in labels]
    if sorted(p["label"] for p in selected) != sorted(labels):
        sys.exit("Missing or duplicate provider")
    print(f"Agent: {selected[0]['config']['model']} ({', '.join(variants)})")
    repeat = 3 if args.profile in ("release", "matrix") else 1
    flags = [
        "--filter-providers",
        "^(" + "|".join(labels) + ")$",
        "--repeat",
        str(repeat),
    ]
    if args.profile == "smoke":
        index = 1 if args.case is None else args.case
        if not 1 <= index <= len(tests) or any(
            not t["description"].startswith(f"{i} ") for i, t in enumerate(tests, 1)
        ):
            sys.exit("Invalid smoke case")
        flags += ["--filter-pattern", f"^{index} "]
        print(tests[index - 1]["description"])
        tests = [tests[index - 1]]
    return path, flags, len(tests) * repeat * len(labels), 160_000


def execute(path, flags, args, count, reserve):
    binary = ROOT / "node_modules/.bin/promptfoo"
    if not binary.is_file():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=ROOT, check=True)
    budget.initialize(args.budget_tokens, count, reserve)
    result = subprocess.run(
        [
            str(binary),
            "eval",
            "--config",
            str(path),
            "--max-concurrency",
            "1",
            "--no-cache",
            "--no-table",
            "--no-share",
            *flags,
        ],
        env={
            **os.environ,
            "EVAL_JUDGE": args.judge,
            "EVAL_KIND": "agent" if args.task == "eval" else "controls",
            "PROMPTFOO_DISABLE_TELEMETRY": "1",
            "PROMPTFOO_DISABLE_UPDATE": "1",
            "PROMPTFOO_DISABLE_REMOTE_GENERATION": "true",
        },
        check=False,
    )
    state = budget.status()
    print(
        f"Completed {state['completed']}/{count}. Reported tokens: {state['spent']:,}/{state['limit']:,}."
    )
    if state["stop"] or state["completed"] != count:
        sys.exit(
            state["stop"]
            or "Incomplete evaluation. Check Promptfoo before authorizing another run."
        )
    return result.returncode


def main():
    args = parse()
    path, flags, count, reserve = plan(args)
    print(
        f"{count} case{'s' if count != 1 else ''}. Estimated usage including judge: {count * reserve:,} tokens. "
        f"Reserve per case: {reserve:,}. Budget: {args.budget_tokens or 'unset'}.",
        "A running case may exceed the budget.",
        flush=True,
    )
    if not args.run:
        print("Preview only. No model calls.")
        return 0
    if args.budget_tokens < reserve:
        sys.exit("Budget below the first case reserve")
    if (
        args.profile == "matrix"
        and not Path(os.environ.get("EVAL_TEMPLATE_AGENTS", "")).is_file()
    ):
        sys.exit("Set EVAL_TEMPLATE_AGENTS to a template AGENTS.md for the matrix")
    with tempfile.TemporaryDirectory(prefix="startup-evals-") as work:
        os.environ["EVAL_WORK"] = work
        return execute(path, flags, args, count, reserve)


if __name__ == "__main__":
    sys.exit(main())
