"""Promptfoo `beforeAll` hook: one committed project per rule variant and cluster."""

import os
import sys
from pathlib import Path

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE.parents[1]))

import workspaces  # noqa: E402

HEADING = "### Resource requests and limits"


def rule_variants() -> dict[str, str | None]:
    shipped = workspaces.shipped_skill()
    faulty = (SUITE / "faulty-rule.md").read_text()
    variants: dict[str, str | None] = {
        "shipped": shipped,
        "faulty": workspaces.replace_section(shipped, HEADING, faulty),
        # The last release before the rule existed.
        "without": workspaces.skill_at(os.environ.get("EVAL_BASELINE", "v0.1.73")),
    }
    if os.environ.get("EVAL_TEMPLATE_AGENTS"):
        variants["template"] = None
    return variants


def beforeAll(context, _details=None):
    workspaces.build_agent_homes()
    for rule, skill in rule_variants().items():
        for cluster in ("own", "shared"):
            project = workspaces.build_project(
                workspaces.work_dir() / "resource-decisions" / rule / cluster,
                SUITE / "project",
                skill,
            )
            if rule == "template":
                instructions = Path(os.environ["EVAL_TEMPLATE_AGENTS"]).read_text()
                (project / "AGENTS.md").write_text(instructions)
            if cluster == "shared":
                settings = project / "deployment/group_vars/all.yml"
                settings.write_text(
                    settings.read_text()
                    + "startup_cluster_managed: false\nstartup_namespace_policy: true\n"
                )
            workspaces.commit_project(project)
    return context
