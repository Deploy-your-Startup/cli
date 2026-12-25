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
    review = ast.parse((hub / "windmill_factory/line_review.py").read_text())
    rules = next(
        ast.literal_eval(node.value)
        for node in review.body
        if isinstance(node, ast.Assign)
        and getattr(node.targets[0], "id", None) == "RULES"
    )
    target = workspaces.work_dir() / "plan-review"
    project = workspaces.build_project(target, SUITE / "project", None)
    (project / "AGENTS.md").write_text(
        values["BASE"]
        + values["STAGES"]["plan_review"]
        + "\n"
        + rules["planning"]["plan_review"]
    )
    workspaces.commit_project(project)
    return context
