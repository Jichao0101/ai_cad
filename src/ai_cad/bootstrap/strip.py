"""Bind the admitted operations and their preconditions."""
from dataclasses import asdict
from functools import partial

from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.domain.steering_wheel.half import observe
from ai_cad.domain.steering_wheel.strip import Permit, Policy
from ai_cad.workflow.nodes.steering_wheel import strip
from .surface import callbacks


def validate(task, args, history, *, workspace, policy, parent, role):
    expected = {"surface", "input_version", "parent" if parent else "retention"}
    if (set(args) != expected or args["input_version"] != task.input_version or args["surface"] != role
            or (parent and not isinstance(args["parent"], str))):
        raise ValueError("Wrong target")
    if parent:
        receipts = [o["result"] for o in history if o["tool"] == parent
                    and o["result"].get("artifact") == args["parent"]]
        if len(receipts) != 1 or receipts[0]["status"] != "trial_ready":
            raise ValueError("Missing verified parent")
        try:
            stored = workspace.lookup(args["parent"])[1]
        except (OSError, KeyError, TypeError, RuntimeError) as exc:
            raise ValueError("Unverified upstream result") from exc
        if stored != receipts[0]:
            raise ValueError("Changed receipt")
        return
    context = {"document": task.document, "observations": history}
    current = observe(dict(_context=context, input_version=task.input_version),
                      scope=policy.permit.scope, edition=policy.permit.edition)
    if (not history or history[-1]["tool"] != "evidence.half" or current.get("decision") != "candidate"
            or fingerprint(current) != fingerprint(history[-1]["result"])):
        raise ValueError("Missing current half-model evidence")
    rows = {o["args"]["surface"]: o["result"] for o in history if o["tool"] == "cad.topology"
            and o["args"]["surface"] in policy.permit.scope.roles}
    policy.rule(rows, args["retention"])


def strip_trials(workspace, permit):
    if set(workspace.protected) != set(permit.scope.roles) or workspace.seam:
        raise ValueError("Protect the whole input")
    policy = Policy(permit)
    apply, query = callbacks(workspace, strip, policy=policy)
    version = fingerprint(["strip-v3", workspace.source.version, asdict(permit)])
    entries = []
    for op, role, parent, label in (
            ("cad.trim_strip", permit.spoke, "", "从轮圈连接边向内保留指定长度并截断"),
            ("cad.extend_strip", permit.spoke, "cad.trim_strip", "从已核对截断边重构至对称面"),
            ("cad.join_strip", permit.rim, "cad.extend_strip", "连接轮圈并保留镜像端部")):
        tool = Tool(op, "cad", label, writes=True, version=version,
                    inputs=("surface:role", "parent:observed_id" if parent else "retention:mm"),
                    outputs=("artifact:observed_id", "readback"), requires=(permit.authority, role),
                    checks=("保留侧", "端边", "面积", "保护区域", "保存读回"),
                    effect="发泡分支独立副本", recovery="核实候选与上游版本，结果不明时隔离")
        entries.append(Binding(tool, apply,
                               validate=partial(validate, workspace=workspace, policy=policy, parent=parent, role=role),
                               query=query,
                               unavailable=workspace.source.unavailable, roles=(role,), planned_trial=True,
                               parent_tool=parent, report_root=str(workspace.root)))
    return tuple(entries)
