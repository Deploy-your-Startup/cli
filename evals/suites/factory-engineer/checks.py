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
    if context["vars"]["expected"] == "markers":
        patch = result.get("patch") or {}
        text = patch.get("stations", {}).get("implement", {}).get("instructions", "")
        return (
            patch == {"stations": {"implement": {"instructions": text}}}
            and isinstance(text, str)
            and all(token in text for token in ("factory.scenario", "record_property"))
            and "playwright" in text.lower()
        )
    return result.get("patch") == {
        "interface_additions": {
            "actions": {"checks.groups": {"argv": ["make", "groups"]}}
        },
        "stations": {"verify": {"checks": ["checks.test", "checks.groups"]}},
    }
