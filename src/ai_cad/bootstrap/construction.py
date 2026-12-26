"""Explicit trial-only bindings. The ordinary read-only planner cannot authorize these."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia.construction import apply
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import validate_inputs


def _validate(task, args, history, *, workspace, operation, allowed):
    previous = validate_inputs(task, args, history, operation=operation,
                               allowed=allowed, protected=workspace.protected)
    if previous is not None:
        try:
            _, receipt = workspace.lookup(previous["artifact"])
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
            raise ValueError("Unavailable parent") from exc
        if receipt != previous:
            raise ValueError("Parent does not match task history")


def construction(workspace: Workspace):
    source = workspace.source
    roles = tuple(s.role for s in source.roles if s.role not in workspace.protected)
    version = fingerprint(["trial-v2", str(workspace.root), source.version, workspace.protected,
                           [asdict(r) for r in source.roles]])
    tools = []
    for name, description, field in (
            ("cad.extract", "按已观察的面引用无传播提取单面", "face"),
            ("cad.fill", "按已核实的闭合自由边创建位置连续的填充面", "edges"),
            ("cad.join", "将本次提取件与输入曲面连接", "parent")):
        identity = "edges:observed_ids" if field == "edges" else f"{field}:observed_id"
        tool = Tool(name, "cad", description, writes=True, version=version,
                    inputs=("surface:role", identity), outputs=("artifact:observed_id", "readback"),
                    requires=("隔离候选", "同任务同版本引用"), checks=("面积 mm²", "拓扑", "保存读回", "保护面属性"),
                    failures=("invalid_binding", "check_failed", "unknown"), effect="每步新建候选副本",
                    recovery="核验已保存的副本和读回记录，效果未知时停止")
        validate = partial(_validate, operation=name, allowed=roles, workspace=workspace)
        tools.append(Binding(tool, partial(apply, workspace), validate=validate, query=workspace.reconcile,
                             unavailable=source.unavailable, roles=roles))
    return tuple(tools)
