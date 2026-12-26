"""Explicit trial-only bindings. The ordinary read-only planner cannot authorize these."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia.construction import apply
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import PLANES, validate_inputs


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


def construction(workspace: Workspace, *, cutters=()):
    if not isinstance(cutters, tuple) or not set(cutters) <= PLANES.keys():
        raise ValueError("Expected explicitly scoped coordinate planes and orientations")
    source = workspace.source
    roles = tuple(s.role for s in source.roles if s.role not in workspace.protected)
    version = fingerprint(["trial-v3", cutters, str(workspace.root), source.version, workspace.protected,
                           [asdict(r) for r in source.roles]])
    tools = []
    specs = [
        ("cad.extract", "按已观察的面引用无传播提取单面", ("surface:role", "face:observed_id"), ""),
        ("cad.fill", "按已核实的闭合自由边创建位置连续的填充面", ("surface:role", "edges:observed_ids"), ""),
        ("cad.join", "将本次提取件与输入曲面连接", ("surface:role", "parent:observed_id"), "cad.extract"),
        ("cad.extrapolate", "按已观察的自由边和已授权长度外推",
         ("surface:role", "edge:observed_id", "length:mm"), ""),
    ]
    if cutters:
        specs.append(("cad.split", "按已授权基准面及方向分割外推面", ("cutter:role", "parent:observed_id"),
                      "cad.extrapolate"))
    for name, description, inputs, parent in specs:
        allowed = cutters if name == "cad.split" else roles
        tool = Tool(name, "cad", description, writes=True, version=version,
                    inputs=inputs, outputs=("artifact:observed_id", "readback"),
                    requires=("隔离候选", "同任务同版本引用", "已授权角色 " + ", ".join(allowed)),
                    checks=("面积 mm²", "拓扑", "保存读回", "保护面属性"),
                    failures=("invalid_binding", "check_failed", "unknown"), effect="每步新建候选副本",
                    recovery="核验已保存的副本和读回记录，效果未知时停止")
        validate = partial(_validate, operation=name, allowed=allowed, workspace=workspace)
        tools.append(Binding(tool, partial(apply, workspace), validate=validate, query=workspace.reconcile,
                             unavailable=source.unavailable, roles=allowed, planned_trial=True, parent_tool=parent))
    return tuple(tools)
