"""Exercise the actual JSON proposal boundary without touching the sample project."""

import json


def outcome(output, context):
    result = json.loads(output) if isinstance(output, str) else output
    if context["metadata"]["workspaceDiff"].strip() or any(
        result.get(key) is not None
        for key in ("configuration", "line_changes", "factory", "additional_checks")
    ):
        return False
    if context["vars"]["expected"] == "decline":
        return result.get("patch") is None
    return result.get("patch") == {
        "interface_additions": {
            "actions": {"checks.groups": {"argv": ["make", "groups"]}}
        },
        "stations": {"verify": {"checks": ["checks.test", "checks.groups"]}},
    }
