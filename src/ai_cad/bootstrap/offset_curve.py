"""Opt-in single curve offset. No model-supplied document paths or feature names."""
from dataclasses import asdict
from functools import partial

from ai_cad.contracts import Tool
from ai_cad.contracts.parameter import number
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.cad.offset_curve import OffsetCurve
from .candidate import callbacks
from .projected_gap import validate


def curve_trial(workspace, role, parent_tool, operation: OffsetCurve):
    src = workspace.source
    if not parent_tool or role not in src.roles or not role.groups or role.role not in workspace.protected:
        raise ValueError("Expected a protected surface and verified upstream operation")

    def check(task, args, history):
        if (type(args.get("reverse")) is not bool or not number(args.get("distance"))
                or args["distance"] <= operation.tolerance_mm):
            raise ValueError("Invalid offset request")
        validate(task, {k: v for k, v in args.items() if k not in ("reverse", "distance")}, history,
                 workspace=workspace, role=role, parent_tool=parent_tool)

    tool = Tool("cad.offset_curve", "cad", "对任务指定的单条曲线在指定平面上做一次定向偏置",
                inputs=("surface:role", "parent:observed_id", "distance:mm", "reverse:bool"),
                outputs=("artifact:observed_id", "readback"), requires=(parent_tool,), writes=True,
                checks=("支撑引用", "方向", "最近距离", "保存重开"), effect="独立副本上的一条偏置曲线",
                recovery="失败时保留父件，结果不明时仅核对回执",
                version=fingerprint(["curve-v1", asdict(operation), asdict(role), parent_tool,
                                     src.version, str(workspace.root)]))
    build, inspect = callbacks(workspace, role, operation)
    return Binding(tool, partial(workspace.apply, build=build, inspect=inspect), validate=check,
                   query=partial(workspace.reconcile, inspect=inspect), unavailable=src.unavailable,
                   roles=(role.role,), planned_trial=True, parent_tool=parent_tool, report_root=str(workspace.root))
