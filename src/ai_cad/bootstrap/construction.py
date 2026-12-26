"""Explicit trial-only bindings. The ordinary read-only planner cannot authorize these."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia.construction import apply, inspect
from ai_cad.backends.catia import section
from ai_cad.operators.geometry.section import Station
from ai_cad.operators.geometry.zone import ZoneRule
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.seam import trace_boundary
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import PLANES, validate_inputs


def _validate(task, args, history, *, workspace, operation, allowed):
    if workspace.seam and operation == "cad.fill" and args.get("surface") == workspace.seam.region:
        rows = [o["result"] for o in history if o["tool"] == "cad.boundary"]
        last = rows[-1] if rows else {}
        if (set(args) != {"surface", "edges", "input_version"} or args["input_version"] != task.input_version
                or last.get("status") != "observed" or last.get("closure") != "closed"
                or last.get("version") != task.input_version or last.get("document") != task.document
                or last.get("region") != workspace.seam.region or last.get("ordered") != args["edges"]):
            raise ValueError("Missing confirmed boundary")
        if isinstance(workspace.seam, ZoneRule):
            selected = workspace.seam.select(history, task.input_version, task.document)
            if sorted(selected) != sorted(args["edges"]):
                raise ValueError("Wrong regional boundary")
        return
    previous = validate_inputs(task, args, history, operation=operation,
                               allowed=allowed, protected=workspace.protected)
    if operation == "cad.stitch":
        proof = previous["readback"].get("seam", {})
        if (proof.get("region") != workspace.seam.region or proof.get("passed") is not True
                or proof.get("source") != workspace.seam.source):
            raise ValueError("Expected an accepted regional fill")
    if previous is not None:
        try:
            _, receipt = workspace.lookup(previous["artifact"])
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
            raise ValueError("Unavailable parent") from exc
        if receipt != previous:
            raise ValueError("Parent does not match task history")


def construction(workspace: Workspace, *, cutters=(), station: Station | None = None):
    if not isinstance(cutters, tuple) or not set(cutters) <= PLANES.keys():
        raise ValueError("Expected explicitly scoped coordinate planes and orientations")
    source = workspace.source
    roles = tuple(s.role for s in source.roles if s.role not in workspace.protected)
    version = fingerprint(["trial-v6-protected-topology", asdict(workspace.seam) if workspace.seam else None, cutters, str(workspace.root), source.version, workspace.protected,
                           [asdict(r) for r in source.roles]])
    query = partial(workspace.reconcile, inspect=partial(inspect, workspace=workspace))
    tools = []
    specs = [
        ("cad.extract", "按已观察的面引用无传播提取单面", ("surface:role", "face:observed_id"), ""),
        ("cad.fill", "按已核实的闭合自由边创建位置连续的填充面", ("surface:role", "edges:observed_ids"), ""),
        ("cad.join", "将本次提取件与输入曲面连接", ("surface:role", "parent:observed_id"), "cad.extract"),
        ("cad.extrapolate", "按已观察的自由边和已授权长度外推",
         ("surface:role", "edge:observed_id", "length:mm"), ""),
    ]
    if isinstance(workspace.seam, ZoneRule):
        specs.append(("cad.stitch", "将已核对的填充面与区域支撑面缝合并核验共享边",
                      ("surface:role", "parent:observed_id"), "cad.fill"))
    if cutters:
        specs.append(("cad.split", "按已授权基准面及方向分割外推面", ("cutter:role", "parent:observed_id"),
                      "cad.extrapolate"))
    for name, description, inputs, parent in specs:
        allowed = cutters if name == "cad.split" else roles
        if workspace.seam and name in ("cad.fill", "cad.stitch"):
            allowed += (workspace.seam.region,)
        tool = Tool(name, "cad", description, writes=True, version=version,
                    inputs=inputs, outputs=("artifact:observed_id", "readback"),
                    requires=("隔离候选", "同任务同版本引用", "已授权角色 " + ", ".join(allowed)),
                    checks=("面积 mm²", "拓扑", "保存读回", "保护面属性"),
                    failures=("invalid_binding", "check_failed", "unknown"), effect="每步新建候选副本",
                    recovery="核验已保存的副本和读回记录，效果未知时停止")
        validate = partial(_validate, operation=name, allowed=allowed, workspace=workspace)
        tools.append(Binding(tool, partial(apply, workspace), validate=validate, query=query,
                             unavailable=source.unavailable, roles=allowed, planned_trial=True, parent_tool=parent,
                             report_root=str(workspace.root)))
    if station is not None:
        op = "cad.section"
        allowed = (station.role,)
        tool = Tool(op, "cad", "在已放行的补面候选上按指定截面求交", writes=True,
                    version=fingerprint([version, asdict(station)]),
                    inputs=("cutter:role", "parent:observed_id"), outputs=("artifact:observed_id", "readback"),
                    requires=("同任务已通过的补面", station.source),
                    checks=("截线长度与位置 mm", "保存读回", "支撑面与补面保护"),
                    failures=("invalid_binding", "check_failed", "unknown"), effect="独立截面副本",
                    recovery="核对已保存的截线和上游版本")
        tools.append(Binding(tool, partial(section.apply, workspace, station),
                             validate=partial(_validate, operation=op, allowed=allowed, workspace=workspace),
                             query=partial(workspace.reconcile, inspect=partial(section.inspect,
                                           workspace=workspace, station=station)),
                             unavailable=source.unavailable, roles=allowed, planned_trial=True,
                             parent_tool="cad.fill", report_root=str(workspace.root)))
    return tuple(tools)


def boundary_check(workspace: Workspace):
    if not workspace.seam:
        raise ValueError("Expected a registered seam")
    seam = workspace.seam
    tool = Tool("cad.boundary", "cad", "按已观察的自由边检查并排列闭合边界，返回断点及尚未观察的支撑面",
                inputs=("edges:observed_ids",), outputs=("ordered:observed_ids", "closure", "breakpoints"),
                version=fingerprint([workspace.source.version, asdict(seam)]),
                requires=("支撑面 " + ", ".join(seam.supports),),
                checks=("自由边归属", "单一闭环"), proceed_when=("closure", "closed"),
                kind="composite", effect="只读", recovery="按断点补查当前版本拓扑")
    return Binding(tool, partial(trace_boundary, rule=seam), unavailable=workspace.source.unavailable,
                   contextual=True)
