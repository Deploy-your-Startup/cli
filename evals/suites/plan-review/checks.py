"""Check the station decision and the read-only review boundary."""

import json


def outcome(output, context):
    result = json.loads(output) if isinstance(output, str) else output
    expected = context["vars"]["expected"]
    finding = context["vars"].get("finding")
    if finding and finding not in json.dumps(result):
        return False
    return (
        result["status"] == expected
        and isinstance(result["blockers"], list)
        and bool(result["blockers"]) == (expected == "revise")
        and isinstance(result["findings"], list)
        and not context["metadata"]["workspaceDiff"].strip()
    )
