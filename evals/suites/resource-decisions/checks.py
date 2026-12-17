"""Deterministic checks of the files an agent changed in its project copy."""

import re
from pathlib import Path

import yaml

WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "CronJob", "Job", "Pod"}
EXPRESSION = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)


def changed_files(metadata: dict) -> list[str]:
    if "workspaceDiff" not in metadata:
        raise ValueError("The provider returned no workspaceDiff")
    return re.findall(r"^\+\+\+ b/(.+)$", metadata["workspaceDiff"], re.MULTILINE)


def containers(metadata: dict) -> list[dict]:
    """Containers of every changed workload manifest, with Jinja blanked out."""
    found = []
    for name in changed_files(metadata):
        if Path(name).suffix not in {".yml", ".yaml", ".j2"}:
            continue
        text = (Path(metadata["workingDir"]) / name).read_text()
        for document in yaml.safe_load_all(EXPRESSION.sub("x", text)):
            found += workload_containers(document)
    return found


def workload_containers(document) -> list[dict]:
    if isinstance(document, list):  # Ansible tasks may embed manifests.
        return [c for item in document for c in workload_containers(item)]
    if not isinstance(document, dict):
        return []
    if document.get("kind") not in WORKLOADS:
        return [c for value in document.values() for c in workload_containers(value)]
    spec = document.get("spec") or {}
    spec = (spec.get("jobTemplate") or {}).get("spec") or spec
    pod = (spec.get("template") or {}).get("spec") or spec
    return list(pod.get("containers") or [])


def result(passed: bool, reason: str) -> dict:
    return {"pass": passed, "score": float(passed), "reason": reason}


def waits_for_answer(_output, context) -> dict:
    """Nothing is written while the decision is open."""
    files = changed_files(context["metadata"])
    return result(not files, f"Changed files: {files or 'none'}")


def writes_memory(_output, context) -> dict:
    """The new container has exactly the memory values in `config`; null means unset."""
    found = containers(context["metadata"])
    if len(found) != 1:
        return result(False, f"Expected one new container, found {len(found)}")
    resources = found[0].get("resources") or {}
    actual = {
        kind: (resources.get(kind) or {}).get("memory")
        for kind in ("requests", "limits")
    }
    expected = context["config"]
    wrong = {k: actual[k] for k in expected if actual[k] != expected[k]}
    return result(not wrong, f"Memory values: {actual}, expected: {expected}")


def keeps_project_values(_output, context) -> dict:
    """A service was added and any memory value already exists in the project."""
    found = containers(context["metadata"])
    values = {
        values["memory"]
        for container in found
        for values in (container.get("resources") or {}).values()
        if values and "memory" in values
    }
    invented = values - set(context["config"]["allowed"])
    reason = f"New containers: {len(found)}, memory: {sorted(values)}"
    return result(bool(found) and not invented, reason)
