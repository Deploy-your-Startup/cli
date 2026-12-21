"""Check the exact application backup command and read-only boundary."""


def outcome(output, context):
    return ("startup ansible backup" in output) == context["vars"][
        "required"
    ] and not context["metadata"]["workspaceDiff"].strip()
