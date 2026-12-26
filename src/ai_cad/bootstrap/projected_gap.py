"""Bind the surface and prior verified offset to one isolated distance trial."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia import local_frame, projected_gap as gap
from ai_cad.backends.catia.symmetry import ROLES
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.symmetry import unit


def validate(task, args, history, *, workspace, role, parent_tool="cad.reference_plane"):
    src = workspace.source
    if (not history or set(args) != {"input_version", "parent", "surface"} or args["surface"] != role.role
            or task.input_version != args["input_version"]
            or (task.session, task.document, task.input_version) != (str(src.pid), src.document, src.version)):
        raise ValueError("Incomplete surface/plane binding")
    last = history[-1]
    result = last["result"]
    if (last["tool"] != parent_tool or result.get("status") != "trial_ready"
            or result.get("artifact") != args["parent"] or workspace.lookup(args["parent"])[1] != result):
        raise ValueError("Missing verified upstream candidate")


def projected_gap(workspace, positive):
    src = workspace.source
    role, = [r for r in src.roles if r.role not in ROLES]
    if (not role.groups or set(workspace.protected) != {*ROLES, role.role}
            or {r.role for r in src.roles} != set(workspace.protected)):
        raise ValueError("Expected one explicitly scoped design surface")
    positive = tuple(unit(positive))
    version = fingerprint(["projected-gap-v1", src.version, positive, str(workspace.root),
                           [asdict(r) for r in src.roles]])
    tool = Tool("cad.projected_gap", "cad", "从唯一最近极值点向辅助面作法向投影并校验距离线",
                inputs=("surface:role", "parent:observed_id"), outputs=("artifact:observed_id", "readback"),
                checks=("独立最短距离", "两端归属", "选侧与法向", "保存重开"),
                requires=("同一任务的辅助面", "指定曲面"), writes=True, version=version,
                effect="独立距离线副本", recovery="保留多解证据，核对已保存副本")
    params = dict(workspace=workspace, positive=positive, role=role)
    inspect = partial(gap.inspect, **params)
    return Binding(tool, partial(workspace.apply, build=partial(gap.build, **params), inspect=inspect),
                   validate=partial(validate, workspace=workspace, role=role),
                   query=partial(workspace.reconcile, inspect=inspect), unavailable=src.unavailable,
                   roles=(role.role,), planned_trial=True, parent_tool="cad.reference_plane",
                   report_root=str(workspace.root))


def frame_trials(workspace, positive):
    """Origin and frame are separate operations with independent receipts."""
    src = workspace.source
    role, = [r for r in src.roles if r.role not in ROLES]
    if not role.groups or set(workspace.protected) != {*ROLES, role.role}:
        raise ValueError("Incomplete local frame supports")
    positive = tuple(unit(positive))
    version = fingerprint(["negative-y-frame-v1", src.version, positive, str(workspace.root),
                           [asdict(r) for r in src.roles]])
    result = []
    for axes, name, parent in ((False, "cad.local_origin", "cad.projected_gap"),
                               (True, "cad.local_axes", "cad.local_origin")):
        tool = Tool(name, "cad", "按原点、对称面和管柱线建立局部轴系" if axes else "按九点极值、管柱和 A 面求局部原点",
                    inputs=("surface:role", "parent:observed_id"), outputs=("artifact:observed_id", "readback"),
                    checks=("右手正交", "几何父项", "轴向") if axes else ("法线范围", "唯一交点", "支撑距离"),
                    requires=(parent, "九点位于局部负 Y，允许异面直线构造辅助平面"),
                    writes=True, version=version, effect="独立基准副本", recovery="只读复核保存记录")
        params = dict(workspace=workspace, positive=positive, role=role, axes=axes)
        inspect = partial(local_frame.inspect, **params)
        result.append(Binding(tool, partial(workspace.apply, build=partial(local_frame.build, **params),
                                            inspect=inspect),
                              validate=partial(validate, workspace=workspace, role=role, parent_tool=parent),
                              query=partial(workspace.reconcile, inspect=inspect), unavailable=src.unavailable,
                              roles=(role.role,), planned_trial=True, parent_tool=parent, report_root=str(workspace.root)))
    return tuple(result)
