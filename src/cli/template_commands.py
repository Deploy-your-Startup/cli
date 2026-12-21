"""Copier lifecycle for application templates; shared-role sync stays separate."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import click
import yaml
from copier import run_copy, run_update
from copier.main import Worker

DEFAULT_TEMPLATE = "https://github.com/Deploy-your-Startup/django-backend-template.git"
VUE_TEMPLATE = "https://github.com/Deploy-your-Startup/vue-django-template.git"
VUE_TEMPLATE_VERSION = "d6bc3d6cca92e690825acad6d78705abfe5bcdea"
VUE_COMPACT_TEMPLATE = (
    "https://github.com/Deploy-your-Startup/vue-django-compact-template.git"
)
VUE_COMPACT_TEMPLATE_VERSION = "3587414f79c72eb92572a06607b74980e3dbb1f5"
VUE_NESTJS_TEMPLATE = "https://github.com/Deploy-your-Startup/vue-nestjs-template.git"
VUE_NESTJS_TEMPLATE_VERSION = "1d922afb07ea8c7c057eddd0299304fc2a873ebe"
PITCH_TEMPLATE = "https://github.com/Deploy-your-Startup/pitch-template.git"
# The tested immutable DEFAULT_TEMPLATE revision this CLI bootstraps. This
# is the only place the default template version is pinned; installers and
# docs call `startup bootstrap` without --template-version.
DEFAULT_TEMPLATE_VERSION = "61703f3f44cabcdc58e80cbcce6c0dcfb1f0570e"
PITCH_TEMPLATE_VERSION = "beb1649ea7d7a3cd98855b52f073f2a815889443"

ANSWERS_FILE = ".copier-answers.yml"
PUBLIC_FIELDS = {
    "project_name",
    "base_domain",
    "github_username",
    "additional_domains",
    "deploy_repo_name",
    "deploy_repository",
    "deploy_ref",
    "docker_registry_host",
    "postgres_version",
    "k8s_namespace",
    "ci_key",
    "user_key",
    "kpis_website_id",
}
PROTECTED = ("deployment/group_vars/**",)
# Agent harness files a template owns. Projects customize AGENTS.md freely, but
# these should match the template; a template may list its own under `harness`
# in startup-template.yml. ADRs 0001-0099 are template-reserved (ADR 0003).
DEFAULT_HARNESS = (
    "docs/architecture/00[0-9][0-9]-*.md",
    "docs/testing-policy.md",
    ".github/git-commit-instructions.md",
    "tests/test_agent_links_integration.py",
)


def require_committed_template(source: str, version: str) -> None:
    """Keep Copier baselines reachable instead of recording temporary draft commits."""
    local_source = Path(source).expanduser()
    if (
        version == "HEAD"
        and (local_source / ".git").exists()
        and git(local_source, "status", "--porcelain")
    ):
        raise click.ClickException(
            "Commit local template changes before using HEAD; "
            "Copier updates require a reachable baseline commit."
        )


def template_supports_shared_cluster(source: str, version: str) -> bool:
    """Inspect the shared-cluster contract before any account/server setup."""
    require_committed_template(source, version)
    with Worker(
        src_path=source, vcs_ref=version, skip_tasks=True, quiet=True
    ) as worker:
        manifest = worker.template.local_abspath / "startup-template.yml"
        if not manifest.is_file():
            return False
        values = yaml.safe_load(manifest.read_text())
        return (
            isinstance(values, dict)
            and values.get("schema") == 1
            and values.get("shared_cluster") is True
        )


def template_authentication(source: str, version: str) -> str | None:
    """Inspect public template capabilities without rendering or running tasks."""
    require_committed_template(source, version)
    with Worker(
        src_path=source, vcs_ref=version, skip_tasks=True, quiet=True
    ) as worker:
        manifest = worker.template.local_abspath / "startup-template.yml"
        if not manifest.is_file():
            return None
        values = yaml.safe_load(manifest.read_text())
        provider = values.get("authentication") if isinstance(values, dict) else None
        if provider not in (None, "auth0", "oidc"):
            raise click.ClickException("Unsupported template authentication provider.")
        return provider


def template_kpis(source: str, version: str) -> bool:
    """Inspect whether a template requests shared KPI tracking at bootstrap."""
    require_committed_template(source, version)
    with Worker(
        src_path=source, vcs_ref=version, skip_tasks=True, quiet=True
    ) as worker:
        manifest = worker.template.local_abspath / "startup-template.yml"
        if not manifest.is_file():
            return False
        values = yaml.safe_load(manifest.read_text())
        return isinstance(values, dict) and values.get("kpis") is True


def template_uses_deploy(source: str, version: str) -> bool:
    """Whether the template calls a shared repository it is told about.

    Such templates ask for ``deploy_repository`` and so need no per-owner
    ``deploy-your-startup`` copy; older ones render ``<owner>/deploy-your-startup``.
    """
    require_committed_template(source, version)
    with Worker(
        src_path=source, vcs_ref=version, skip_tasks=True, quiet=True
    ) as worker:
        return "deploy_repository" in worker.template.questions_data


def git(project: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=project, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def require_clean_project(project: Path) -> Path:
    project = project.resolve()
    if git(project, "rev-parse", "--show-toplevel") != str(project):
        raise click.ClickException("--project-dir must be the Git repository root.")
    if git(project, "status", "--porcelain"):
        raise click.ClickException(
            "Commit or isolate local changes before updating the template."
        )
    return project


def parse_data(values: tuple[str, ...]) -> dict[str, str]:
    data = {}
    for item in values:
        key, separator, value = item.partition("=")
        if not separator or key not in PUBLIC_FIELDS:
            raise click.BadParameter(
                "--data accepts only public template fields as KEY=VALUE."
            )
        data[key] = value
    return data


def default_template_version(source: str) -> str:
    """Pinned releases for built-in templates; custom templates track HEAD."""
    if source == DEFAULT_TEMPLATE:
        return DEFAULT_TEMPLATE_VERSION
    if source == VUE_TEMPLATE:
        return VUE_TEMPLATE_VERSION
    if source == VUE_COMPACT_TEMPLATE:
        return VUE_COMPACT_TEMPLATE_VERSION
    if source == VUE_NESTJS_TEMPLATE:
        return VUE_NESTJS_TEMPLATE_VERSION
    if source == PITCH_TEMPLATE:
        return PITCH_TEMPLATE_VERSION
    return "HEAD"


def render_project(
    project: Path,
    replacements: dict[str, str],
    *,
    source: str = DEFAULT_TEMPLATE,
    version: str = "HEAD",
) -> None:
    """Render only public parameters. Vault encryption remains in bootstrap."""
    require_committed_template(source, version)
    data = {
        key.removeprefix("§§deploy_your_startup.").removesuffix("§§"): value
        for key, value in replacements.items()
    }
    if data.keys() - PUBLIC_FIELDS:
        raise click.ClickException("Template data contains an unsupported field.")
    run_copy(
        source,
        project.resolve(),
        data=data,
        vcs_ref=version,
        defaults=True,
        overwrite=True,
        skip_tasks=True,
        quiet=True,
    )


def adoption_data(project: Path) -> dict[str, str]:
    """Read public configuration without decrypting any Vault values."""
    data = {"project_name": project.name}
    for name in ("all.yml", "production.yml"):
        path = project / "deployment/group_vars" / name
        if not path.exists():
            continue
        values = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        if not isinstance(values, dict):
            continue
        for key in PUBLIC_FIELDS - {"additional_domains", "ci_key", "user_key"}:
            value = values.get(key)
            if isinstance(value, str) and "$ANSIBLE_VAULT" not in value:
                data[key] = value
        domains = values.get("additional_domains")
        if isinstance(domains, list):
            data["additional_domains"] = "\n".join(
                f"  - {domain}" for domain in domains
            )
        keys = values.get("ssh_public_keys", [])
        for entry in keys if isinstance(keys, list) else []:
            if not isinstance(entry, dict):
                continue
            public_key = entry.get("key", "")
            if isinstance(public_key, str) and public_key.startswith("ssh-"):
                field = "ci_key" if "ci_key" in entry.get("name", "") else "user_key"
                data[field] = public_key
    remote = git(project, "remote", "get-url", "origin")
    match = re.search(r"github\.com[:/]([^/]+)/", remote)
    if match:
        data["github_username"] = match.group(1)
    return data


def adopt_project(
    project: Path, *, source: str, version: str, data: dict[str, str]
) -> None:
    require_committed_template(source, version)
    project = require_clean_project(project)
    answers = project / ANSWERS_FILE
    if answers.exists() or answers.is_symlink():
        raise click.ClickException(
            "Project already has Copier metadata; use template update."
        )
    parameters = adoption_data(project)
    parameters.update(data)
    # Render the baseline elsewhere. Transferring only Copier-generated answers
    # keeps missing template files deleted and all project customizations intact.
    with tempfile.TemporaryDirectory(prefix="startup-template-adopt-") as temporary:
        generated = Path(temporary).resolve() / "generated"
        run_copy(
            source,
            generated,
            data=parameters,
            vcs_ref=version,
            defaults=True,
            quiet=True,
            skip_tasks=True,
        )
        shutil.copyfile(generated / ANSWERS_FILE, answers)


def harness_patterns(template_root: Path) -> list[str] | tuple[str, ...]:
    """Read the harness list from the template repository, not the rendered output.

    Templates keep startup-template.yml next to copier.yml, outside a Copier
    `_subdirectory`, so a rendered project never contains it.
    """
    manifest = template_root / "startup-template.yml"
    values = yaml.safe_load(manifest.read_text()) if manifest.is_file() else None
    patterns = values.get("harness") if isinstance(values, dict) else None
    return patterns if isinstance(patterns, list) else DEFAULT_HARNESS


def harness_drift(
    project: Path, rendered: Path, patterns: list[str] | tuple[str, ...]
) -> list[str]:
    """Compare template-owned harness files with a fresh render of the template.

    Copier keeps any earlier divergence as a customization, so an update never
    reports a harness file that was edited, deleted or never adopted.
    """
    findings = []
    for pattern in patterns:
        expected = {path.relative_to(rendered) for path in rendered.glob(pattern)}
        actual = {path.relative_to(project) for path in project.glob(pattern)}
        for path in sorted(expected | actual):
            if path not in actual:
                findings.append(f"missing: {path}")
            elif path not in expected:
                findings.append(f"not in template: {path}")
            elif (project / path).read_bytes() != (rendered / path).read_bytes():
                findings.append(f"differs: {path}")
    return findings


def report_harness_drift(
    project: Path, answers: dict, *, version: str, data: dict[str, str]
) -> None:
    parameters = {
        key: value for key, value in answers.items() if not key.startswith("_")
    }
    parameters.update(data)
    with tempfile.TemporaryDirectory(prefix="startup-template-harness-") as temporary:
        rendered = Path(temporary).resolve() / "rendered"
        with Worker(
            src_path=answers["_src_path"],
            dst_path=rendered,
            data=parameters,
            vcs_ref=version,
            defaults=True,
            quiet=True,
            skip_tasks=True,
        ) as worker:
            worker.run_copy()
            patterns = harness_patterns(worker.template.local_abspath)
        findings = harness_drift(project, rendered, patterns)
    if findings:
        click.echo(
            f"Warning: agent harness files differ from the template at {version}:\n  "
            + "\n  ".join(findings)
            + "\nAlign them with the template, change the template, or record why "
            "the project diverges. Project ADRs start at 0100."
        )


def update_project(
    project: Path, *, version: str, data: dict[str, str], dry_run: bool
) -> None:
    project = require_clean_project(project)
    if not (project / ANSWERS_FILE).is_file():
        raise click.ClickException(
            "Project has no Copier metadata; use template adopt first."
        )
    answers = yaml.safe_load((project / ANSWERS_FILE).read_text())
    require_committed_template(answers["_src_path"], version)
    from cli.template_deployment_contract import require_template_deployment

    require_template_deployment(project, answers["_src_path"], version)
    from cli.factory_upgrade import check_import

    check_import(project, dry_run=dry_run)
    from cli.template_deploy_pin import keep_pinned_references, pinned_deployment_data

    # The shared deployment moves with `startup update`, not with its answers.
    pinned = pinned_deployment_data(project)
    data = {**pinned, **data}
    with tempfile.TemporaryDirectory(prefix="startup-template-update-") as temporary:
        target = project
        if dry_run:
            target = Path(temporary).resolve() / "project"
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--quiet",
                    "--no-hardlinks",
                    str(project),
                    str(target),
                ],
                check=True,
            )
            git(target, "remote", "remove", "origin")
        from cli.template_interface import CURRENT, LEGACY, protected_interface

        protected = protected_interface(target, answers["_src_path"], version)
        run_update(
            target,
            exclude=protected,
            vcs_ref=version,
            data=data,
            defaults=True,
            overwrite=True,
            quiet=True,
            skip_tasks=True,
            skip_if_exists=PROTECTED,
        )
        if protected and (target / LEGACY).is_file():
            (target / LEGACY).rename(target / CURRENT)
            click.echo(f"Renamed {LEGACY} to {CURRENT}, preserving project commands.")
        if "deploy_repository" in pinned:
            for name in keep_pinned_references(target, data["deploy_repository"]):
                click.echo(f"Kept this project's shared deployment pin in {name}.")
        conflicts = git(target, "diff", "--name-only", "--diff-filter=U")
        patch = git(
            target,
            "diff",
            "--",
            ".",
            ":(exclude)deployment/group_vars/**",
            ":(exclude)sprowi/**",
        )
        if patch:
            click.echo(patch)
        new_files = git(target, "ls-files", "--others", "--exclude-standard")
        if new_files:
            click.echo(f"New files:\n{new_files}")
        report_harness_drift(target, answers, version=version, data=data)
        if conflicts:
            raise click.ClickException(
                f"Template update has conflicts; resolve before committing:\n{conflicts}"
            )
        click.echo(
            "Preview complete; original project unchanged."
            if dry_run
            else "Template updated. Review the diff and run project checks before committing."
        )


@click.group("template")
def template():
    """Generate, adopt and update application templates with Copier."""


@template.command("adopt")
@click.option(
    "--project-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=".",
)
@click.option("--template", "source", default=DEFAULT_TEMPLATE, show_default=True)
@click.option("--version", required=True, help="Explicit baseline Git tag or commit.")
@click.option(
    "--data", "values", multiple=True, help="Public template parameter KEY=VALUE."
)
def adopt(project_dir: Path, source: str, version: str, values: tuple[str, ...]):
    """Record a baseline without changing existing project files.

    Existing differences become customizations; past template changes are not
    retroactively applied. No vault operation, commit, push or deploy runs.
    """
    try:
        adopt_project(
            project_dir, source=source, version=version, data=parse_data(values)
        )
    except (subprocess.CalledProcessError, OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Copier baseline recorded. Review and commit .copier-answers.yml.")


@template.command("update")
@click.option(
    "--project-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=".",
)
@click.option(
    "--version",
    default="HEAD",
    show_default=True,
    help="Target Git tag, branch or commit.",
)
@click.option(
    "--data", "values", multiple=True, help="Public template parameter KEY=VALUE."
)
@click.option(
    "--dry-run", is_flag=True, help="Update an isolated clone and show the diff."
)
def update(project_dir: Path, version: str, values: tuple[str, ...], dry_run: bool):
    """Apply template changes while preserving project customizations.

    Also warns when the template's agent harness files (ADRs 0001-0099, testing
    policy, commit conventions) differ from a fresh render of the target version.
    """
    try:
        update_project(
            project_dir, version=version, data=parse_data(values), dry_run=dry_run
        )
    except (subprocess.CalledProcessError, OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
