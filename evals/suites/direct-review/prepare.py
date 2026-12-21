"""Use the actual Hub prompt without executing code from the checkout."""

import ast
import os
import sys
from pathlib import Path

SUITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE.parents[1]))

import workspaces  # noqa: E402


def beforeAll(context, _details=None):
    workspaces.build_agent_homes()
    hub = Path(os.environ.get("EVAL_HUB", SUITE.parents[3] / "startup-factory-hub"))
    source = ast.parse((hub / "windmill_factory/prompts.py").read_text())
    values = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in source.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    target = workspaces.work_dir() / "direct-review"
    project = workspaces.build_project(target, SUITE / "project", None)
    (project / "AGENTS.md").write_text(
        values["BASE"]
        + values["STAGES"]["review"].replace(
            "the approved plan", "the order in context.task"
        )
    )
    workspaces.commit_project(project)
    return context
