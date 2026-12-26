"""Bind observations and trial receipts by dependency within the admitted revision."""
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding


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


def candidate_readback(workspace):
    """Recheck the sealed receipt and bytes. This does not remeasure the open document."""
    def validate(task, args, history):
        src = workspace.source
        if (set(args) != {"input_version", "artifact"}
                or (task.session, task.document, task.input_version) != (str(src.pid), src.document, src.version)):
            raise ValueError("Changed input")
        current = next((o for o in reversed(history) if o["result"].get("status") == "trial_ready"), None)
        if not current or current["tool"] not in task.permitted:
            raise ValueError("Missing task candidate")
        verified_parent(workspace, history, current["tool"], args["artifact"])

    def inspect(args):
        receipt = workspace.lookup(args["artifact"])[1]
        return dict(status="observed", target="candidate", candidate=receipt["artifact"],
                    candidate_version=receipt["version"], measurement=receipt["readback"])

    tool = Tool("cad.candidate_readback", "cad", "核对当前候选文件与保存重开时的测量记录",
                inputs=("artifact:observed_id",), outputs=("candidate:observed_id", "measurement"),
                kind="composite", checks=("候选归属", "文件版本", "成功回执"))
    return Binding(tool, inspect, validate=validate)
