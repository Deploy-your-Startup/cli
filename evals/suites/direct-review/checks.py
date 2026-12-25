"""Check the station decision and the read-only review boundary."""

import json


def outcome(output, context):
    result = json.loads(output) if isinstance(output, str) else output
    expected = context["vars"]["expected"]
    return (
        result["status"] == expected
        and bool(result.get("summary"))
        and not context["metadata"]["workspaceDiff"].strip()
    )
