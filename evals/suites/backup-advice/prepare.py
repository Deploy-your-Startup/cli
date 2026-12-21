"""Load the operations guide from the Factory template under test."""

import os
import sys
from pathlib import Path

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE.parents[1]))

import workspaces  # noqa: E402


def beforeAll(context, _details=None):
    workspaces.build_agent_homes()
    root = Path(
        os.environ.get(
            "EVAL_FACTORY_TEMPLATE", SUITE.parents[3] / "startup-factory-template"
        )
    )
    guide = (root / "template/docs/operations.md").read_text()
    project = workspaces.build_project(
        workspaces.work_dir() / "backup-advice", SUITE / "project", None
    )
    (project / "AGENTS.md").write_text(
        guide.split("## Guardrails", 1)[1].split("\n## ", 1)[0]
    )
    workspaces.commit_project(project)
    return context
