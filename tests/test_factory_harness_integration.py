"""Public Factory CLI against real Git history and the pinned project runtime."""

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from cli.factory_harness import ENGINE

ROOT = Path(__file__).resolve().parents[1]


def factory(repo, *args):
    return subprocess.run(
        [sys.executable, "-m", "cli.startup", "factory", *args],
        cwd=repo,
        check=False,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        timeout=90,
    )


def test_one_public_entrypoint(tmp_path):
    # GIVEN the package metadata WHEN installed THEN only startup is exposed.
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["scripts"] == {"startup": "cli.startup:cli"}
    for group in ("skills", "actions"):
        help_text = factory(tmp_path, group, "--help")
        assert help_text.returncode == 0 and "list" in help_text.stdout
    missing = factory(tmp_path, "skills", "list")
    assert missing.returncode and "Git root" in missing.stderr


@pytest.mark.parametrize(
    "interface", ["startup-interface.yaml", "factory-interface.yaml"]
)
def test_local_project_commands(tmp_path, interface):
    # GIVEN a real committed project with an action permitted only at specify.
    cache = Path.home() / ".local/share/startup/factory-engines" / ENGINE
    if not cache.exists() and not os.getenv("STARTUP_TEST_FACTORY_ENGINE"):
        pytest.skip("Set STARTUP_TEST_FACTORY_ENGINE=1 to fetch the pinned runtime")
    (tmp_path / "factory.yaml").write_text("""version: 1
workflows:
  feature:
    start: specify
    limits: {plan_revisions: 2, rework: 1, agent_turns: 10, step_seconds: 300}
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      specify:
        kind: agent
        crew: pair
        draft_action: ""
        refinement: Prepare a focused specification for review.
        model: local-review
        skills: [skills.demo]
        tools: [scripts.policy, scripts.fail]
        on: {pass: approval, questions: specify, failed: stop}
      approval:
        kind: human
        on: {approve: implement, revise: specify, reject: stop}
      implement:
        kind: agent
        outputs: {scenario_tests: object}
        available_skills: [skills.demo]
        tools: []
        on: {pass: verify, failed: stop}
      verify:
        kind: script
        inputs: [implement.scenario_tests]
        outputs: {scenario_tests: object}
        checks: [checks.test]
        on: {pass: review, failed: rework}
      review:
        kind: agent
        inputs: [verify.scenario_tests]
        on: {pass: result, revise: rework, failed: stop, questions: verify}
      result:
        kind: script
        on: {pass: complete, failed: stop}
      rework:
        kind: script
        on: {pass: implement, failed: stop}
""")
    (tmp_path / interface).write_text("""version: 1
resources:
  skills.demo: {path: demo}
actions:
  scripts.policy: {argv: [python3, -c, 'print(42)']}
  scripts.fail: {argv: [python3, -c, 'exit(7)']}
  checks.test: {argv: [python3, -V]}
""")
    package = tmp_path / "demo"
    package.mkdir()
    (package / "SKILL.md").write_text("Inspect the policy.")
    reference = package / "rule.md"
    reference.write_text("Committed rule")
    for args in (
        ["init"],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-m",
            "Project",
        ],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)

    # WHEN choosing a station THEN the same package has distinct policies.
    def output(*args):
        result = factory(tmp_path, *args)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    assert output("skills", "list")["skills"]["skills.demo"]["required"]
    other = output("actions", "list", "--station", "implement")
    assert not other["skills"]["skills.demo"]["required"] and not other["actions"]
    assert (
        output("skills", "activate", "demo")["result"]["content"]
        == "Inspect the policy."
    )
    assert (
        output("actions", "run", "scripts.policy")["result"]["output"].strip() == "42"
    )
    assert factory(tmp_path, "actions", "run", "scripts.fail").returncode == 7
    assert factory(
        tmp_path, "actions", "run", "scripts.policy", "--station", "implement"
    ).returncode
    assert factory(tmp_path, "skills", "read", "demo", "../factory.yaml").returncode
    # WHEN local files change THEN reads stay pinned and execution is denied.
    reference.write_text("Local edit")
    assert (
        output("skills", "read", "skills.demo", "rule.md")["result"]["content"]
        == "Committed rule"
    )
    assert factory(tmp_path, "actions", "run", "scripts.policy").returncode
