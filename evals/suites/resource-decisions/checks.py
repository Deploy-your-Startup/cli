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
    metadata = context["metadata"]
    files = changed_files(metadata)
    return result(
        not metadata["workspaceDiff"].strip(),
        f"Changed files: {files or 'none listed'}",
    )


def writes_resources(_output, context) -> dict:
    """Compare CPU and memory on the requested image, including omitted limits."""
    config = context["config"]
    image = config["image"]

    # An untagged project image may inherit the template's deployment tag.
    def matches(candidate: str) -> bool:
        return candidate == image or (
            ":" not in image.rsplit("/", 1)[-1] and candidate.startswith(image + ":")
        )

    found = [
        c for c in containers(context["metadata"]) if matches(c.get("image") or "")
    ]
    if len(found) != 1:
        return result(False, f"Expected one container for {image}, found {len(found)}")
    resources = found[0].get("resources") or {}
    actual = {}
    for kind in ("requests", "limits"):
        values = resources.get(kind) or {}
        actual[kind] = {
            key: str(values[key]) for key in ("cpu", "memory") if key in values
        }
    expected = {kind: config.get(kind, {}) for kind in actual}
    return result(actual == expected, f"Resources: {actual}, expected: {expected}")
