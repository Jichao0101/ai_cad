"""Bind observations and trial receipts by dependency within the admitted revision."""


def latest(history, tool, args=None):
    for row in reversed(history):
        if row["tool"] == tool and (args is None or row["args"] == args):
            return row["result"]
    raise ValueError("Missing upstream observation")


def verified_parent(workspace, history, tool, artifact):
    # A linear candidate can outlive a failed child and intervening observations.
    row = next((r for r in reversed(history) if r["result"].get("status") == "trial_ready"), None)
    if (not row or row["tool"] != tool or not isinstance(artifact, str) or not artifact
            or row["result"].get("artifact") != artifact):
        raise ValueError("Missing active parent")
    try:
        stored = workspace.lookup(artifact)[1]
    except (KeyError, TypeError, OSError, RuntimeError) as exc:
        raise ValueError("Unverified upstream result") from exc
    if stored != row["result"]:
        raise ValueError("Changed receipt")
    return stored
