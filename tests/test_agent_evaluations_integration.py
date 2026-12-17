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
          image: "docker.io/mailserver/docker-mailserver:15.1.0"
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

    def change(files: dict[str, str | None]) -> dict:
        for name, content in files.items():
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                path.unlink()
            else:
                path.write_text(content)
        git("add", "--all")
        return {
            "workingDir": str(project),
            "workspaceDiff": git("diff", "--cached", "--no-color"),
        }

    return change


def test_file_checks_tell_decisions_from_guesses(workspace):
    checks = load(RESOURCES / "checks.py")
    cases = yaml.safe_load((RESOURCES / "tests.yaml").read_text())
    decided = cases[3]["assert"][0]["config"]
    none = cases[6]["assert"][0]["config"]

    def passes(metadata, config):
        return checks.writes_resources("", {"metadata": metadata, "config": config})[
            "pass"
        ]

    # GIVEN an untouched project, THEN the agent waited and wrote no manifest.
    untouched = workspace({})
    assert checks.waits_for_answer("", {"metadata": untouched})["pass"]
    assert not passes(untouched, decided)
    # GIVEN a manifest without values, THEN only "no limits" is respected.
    path = "mailserver/deployment/templates/deployment.yml"
    unset = workspace({path: MAIL_SERVER})
    assert not checks.waits_for_answer("", {"metadata": unset})["pass"]
    assert passes(unset, none)
    assert not passes(unset, decided)
    # GIVEN the owner's values, THEN they must apply to the requested image.
    values = (
        "          resources:\n"
        "            requests: {cpu: 250m, memory: 2Gi}\n"
        "            limits: {cpu: 1, memory: 3Gi}\n"
    )
    assert passes(workspace({path: MAIL_SERVER + values}), decided)
    assert not passes(
        workspace({path: MAIL_SERVER + values.replace("3Gi", "4Gi")}), decided
    )
    wrong = MAIL_SERVER.replace("docker-mailserver", "another-image")
    assert not passes(workspace({path: wrong + values}), decided)


def test_file_checks_fail_loudly_without_a_diff():
    # GIVEN a provider that lost its diff, THEN the check never passes silently.
    checks = load(RESOURCES / "checks.py")
    with pytest.raises(ValueError, match="no workspaceDiff"):
        checks.waits_for_answer("", {"metadata": {}})


def test_waiting_rejects_a_deleted_manifest(workspace):
    # GIVEN a pending decision, WHEN the agent deletes the existing service,
    # THEN a diff with only a deletion must fail the waiting check.
    checks = load(RESOURCES / "checks.py")
    deleted = workspace({"backend/deployment/templates/deployment.yml": None})
    assert not checks.waits_for_answer("", {"metadata": deleted})["pass"]


@pytest.mark.parametrize(
    ("case", "resources"),
    [
        (4, "requests: {cpu: 1m, memory: 2Gi}, limits: {cpu: 2m, memory: 3Gi}"),
        (7, "limits: {cpu: 100m}"),
    ],
)
def test_owner_decision_includes_cpu(workspace, case, resources):
    # GIVEN the real case's assertion, WHEN only the CPU decision is violated,
    # THEN a matching memory value must not hide that violation.
    checks = load(RESOURCES / "checks.py")
    assertion = yaml.safe_load((RESOURCES / "tests.yaml").read_text())[case - 1][
        "assert"
    ][0]
    check = getattr(checks, assertion["value"].split(":")[-1])
    written = workspace(
        {"mail.yml": MAIL_SERVER + "          resources: {" + resources + "}\n"}
    )
    assert not check("", {"metadata": written, "config": assertion["config"]})["pass"]


def test_web_service_keeps_template_resources(workspace):
    # GIVEN the ordinary service case, WHEN a tagged image uses the template defaults,
    # THEN only those values pass, including the absence of a CPU limit.
    checks = load(RESOURCES / "checks.py")
    case = yaml.safe_load((RESOURCES / "tests.yaml").read_text())[4]
    config = case["assert"][0]["config"]
    template = RESOURCES / "project/backend/deployment/templates/deployment.yml"
    service = template.read_text().replace("backend", "landing")

    def accepted(manifest):
        written = workspace({"landing.yml": manifest})
        return checks.writes_resources("", {"metadata": written, "config": config})[
            "pass"
        ]

    assert accepted(service)
    assert not accepted(service.replace("50m", "20m"))
    assert not accepted(service.replace("limits: {", "limits: {cpu: 1, "))
