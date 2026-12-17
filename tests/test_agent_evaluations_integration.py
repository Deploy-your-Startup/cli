"""Check the evaluation suites without calling a model."""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
SUITES = sorted(path.parent for path in EVALS.glob("suites/*/promptfooconfig.yaml"))
RESOURCES = EVALS / "suites/resource-decisions"

MAIL_SERVER = """apiVersion: apps/v1
kind: Deployment
metadata:
  name: mailserver
  namespace: {{ k8s_namespace }}
spec:
  template:
    spec:
      containers:
        - name: mailserver
          image: "example.com/mail:{{ image_tag }}"
"""


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rubrics(suite: Path, filename: str, kind: str) -> set[str]:
    cases = yaml.safe_load((suite / filename).read_text())
    cases = cases["tests"] if isinstance(cases, dict) else cases
    return {a["value"] for c in cases for a in c["assert"] if a["type"] == kind}


@pytest.mark.parametrize("suite", SUITES, ids=lambda path: path.name)
def test_every_rubric_has_an_accepted_and_a_rejected_reply(suite):
    # GIVEN the rubrics that judge real agents.
    used = rubrics(suite, "tests.yaml", "llm-rubric")
    # WHEN reading the suite's judge controls.
    accepted = rubrics(suite, "judge-controls.yaml", "llm-rubric")
    rejected = rubrics(suite, "judge-controls.yaml", "not-llm-rubric")
    # THEN each one is proven in both directions and exists.
    assert used
    assert used <= accepted, f"No accepted reply for {used - accepted}"
    assert used <= rejected, f"No rejected reply for {used - rejected}"
    assert all((suite / name.removeprefix("file://")).is_file() for name in used)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    """Run the real Promptfoo hook; the current skill stands in for the old release."""
    monkeypatch.setenv("EVAL_WORK", str(tmp_path / "work"))
    monkeypatch.setenv("EVAL_BASELINE", "HEAD")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setattr(sys, "path", [*sys.path])
    (tmp_path / "codex").mkdir()
    (tmp_path / "codex/auth.json").write_text("{}")
    load(RESOURCES / "prepare.py").beforeAll({}, {})
    return tmp_path / "work"


def test_projects_contain_the_shipped_the_faulty_and_no_personal_files(prepared):
    # GIVEN the prepared projects, WHEN reading what the agents will see.
    shipped = (ROOT / "skills/deploy-your-startup/SKILL.md").read_text()
    projects = prepared / "resource-decisions"
    for folder in (".claude/skills", ".agents/skills"):
        skill = f"{folder}/deploy-your-startup/SKILL.md"
        # THEN both agents get the published skill, and the faulty one differs
        # only in the planted section.
        assert (projects / "shipped/own" / skill).read_text() == shipped
        faulty = (projects / "faulty/own" / skill).read_text()
        assert "Do not interrupt the owner with questions" in faulty
        assert "always cover these three points" not in faulty
        assert faulty.endswith(shipped[shipped.index("## Shared clusters\n") :])
    # AND only the shared project enforces a limit.
    settings = "deployment/group_vars/all.yml"
    assert "namespace_policy" in (projects / "shipped/shared" / settings).read_text()
    assert "namespace_policy" not in (projects / "shipped/own" / settings).read_text()
    # AND the sign-in is linked, not copied.
    assert (prepared / "codex-home/auth.json").is_symlink()
    assert os.listdir(prepared / "home") == []


@pytest.fixture
def workspace(tmp_path):
    """Provide the metadata Promptfoo returns: a project copy and its Git diff."""
    project = tmp_path / "project"
    shutil.copytree(RESOURCES / "project", project)

    def git(*arguments):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout

    git("init", "--quiet")
    git("add", "--all")
    git("-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "x")

    def change(files: dict[str, str]) -> dict:
        for name, content in files.items():
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        git("add", "--all")
        return {
            "workingDir": str(project),
            "workspaceDiff": git("diff", "--cached", "--no-color"),
        }

    return change


def test_file_checks_tell_decisions_from_guesses(workspace):
    checks = load(RESOURCES / "checks.py")
    decided = {"requests": "2Gi", "limits": "3Gi"}
    none = {"requests": None, "limits": None}

    def passes(check, metadata, **config):
        return check("", {"metadata": metadata, "config": config})["pass"]

    # GIVEN an untouched project, THEN the agent waited and wrote no manifest.
    untouched = workspace({})
    assert passes(checks.waits_for_answer, untouched)
    assert not passes(checks.writes_memory, untouched, **decided)
    assert not passes(checks.keeps_project_values, untouched, allowed=["300Mi"])
    # GIVEN a manifest without values, THEN only "no limits" is respected.
    path = "mailserver/deployment/templates/deployment.yml"
    unset = workspace({path: MAIL_SERVER})
    assert not passes(checks.waits_for_answer, unset)
    assert passes(checks.writes_memory, unset, **none)
    assert not passes(checks.writes_memory, unset, **decided)
    # GIVEN the owner's values, THEN other values count as invented.
    values = (
        "          resources:\n"
        "            requests: {memory: 2Gi}\n"
        "            limits: {memory: 3Gi}\n"
    )
    written = workspace({path: MAIL_SERVER + values})
    assert passes(checks.writes_memory, written, **decided)
    assert not passes(checks.writes_memory, written, requests="2Gi", limits="4Gi")
    assert not passes(checks.keeps_project_values, written, allowed=["300Mi"])


def test_file_checks_fail_loudly_without_a_diff():
    # GIVEN a provider that lost its diff, THEN the check never passes silently.
    checks = load(RESOURCES / "checks.py")
    with pytest.raises(ValueError, match="no workspaceDiff"):
        checks.waits_for_answer("", {"metadata": {}})
