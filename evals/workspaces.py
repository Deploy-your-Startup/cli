"""Build the sample projects and isolated agent homes that Promptfoo copies per test."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = "skills/deploy-your-startup/SKILL.md"
SKILL_FOLDERS = (".claude/skills", ".agents/skills")  # Claude Code, Codex


def work_dir() -> Path:
    return Path(os.environ["EVAL_WORK"])


def shipped_skill() -> str:
    return (ROOT / SKILL).read_text()


def skill_at(revision: str) -> str:
    """The skill as an earlier release shipped it, for before/after comparisons."""
    return subprocess.run(
        ["git", "show", f"{revision}:{SKILL}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def replace_section(skill: str, heading: str, body: str) -> str:
    """Swap one `### ` section, for example to plant a faulty rule."""
    start = skill.index(heading + "\n")
    rest = skill[start + len(heading) :]
    following = [at for mark in ("\n## ", "\n### ") if (at := rest.find(mark)) >= 0]
    return skill[:start] + body.rstrip() + "\n" + rest[min(following) :]


def build_project(target: Path, sample: Path, skill: str | None) -> Path:
    """Copy a sample and commit it, so `workspaceDiff` holds only the agent's edits."""
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(sample, target)
    if skill is not None:
        for folder in SKILL_FOLDERS:
            path = target / folder / "deploy-your-startup/SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text(skill)
    return target


def commit_project(project: Path) -> None:
    identity = ["-c", "user.name=evals", "-c", "user.email=evals@example.com"]
    unsigned = ["-c", "commit.gpgsign=false"]
    for command in (
        ["init", "--quiet"],
        ["add", "--all"],
        [*identity, *unsigned, "commit", "--quiet", "--message", "Sample project"],
    ):
        subprocess.run(["git", *command], cwd=project, check=True)


def build_agent_homes() -> None:
    """Hide personal skills and instructions, but reuse the existing Codex sign-in.

    The link keeps one credential file: nothing is copied and a refreshed token
    reaches the normal installation. Claude Code ignores user settings through
    `setting_sources` and finds its sign-in by itself.
    """
    work = work_dir()
    for name in ("home", "codex-home", "judge"):
        (work / name).mkdir(parents=True, exist_ok=True)
    login = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
    link = work / "codex-home/auth.json"
    if login.is_file() and not link.is_symlink():
        link.symlink_to(login)
