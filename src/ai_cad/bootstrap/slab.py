"""Bind the admitted half model and restrict mirroring to its verified solid."""
from dataclasses import asdict
from functools import partial

from .upstream import latest, verified_parent

from ai_cad.backends.catia.slab import SolidOperations
from ai_cad.workflow.nodes.steering_wheel import slab
from .surface import callbacks
from ai_cad.contracts import Tool
from ai_cad.contracts.parameter import number
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint


def validate(task, args, history, *, workspace, rule, mirror):
    fields = {"input_version", "surface", "parent" if mirror else "thickness"}
    if (set(args) != fields or args["surface"] != rule.surface
            or task.input_version != args["input_version"] or rule.version != task.input_version):
        raise ValueError("Changed design input")
    if not mirror:
        if not number(args["thickness"]) or args["thickness"] <= 2*rule.tolerance:
            raise ValueError("Thickness below measurement resolution")
        row = latest(history, "cad.topology", {"surface": rule.surface})
        if (row.get("version") != rule.version or row.get("document") != task.document
                or row.get("status") != "observed" or row.get("roles") != [rule.surface]):
            raise ValueError("Stale observation")
        rule.frame(row)
        return
    if not rule.mirror:
        raise ValueError("Missing left solid")
    verified_parent(workspace, history, "cad.thicken", args["parent"])


def slab_trials(workspace, rule):
    if (rule.version != workspace.source.version or rule.surface not in workspace.protected
            or set(workspace.protected) != {r.role for r in workspace.source.roles}):
        raise ValueError("Protect all approved references")
    entries = []
    apply, query = callbacks(workspace, slab, adapter=SolidOperations, rule=rule)
    for mirror in ([False, True] if rule.mirror else [False]):
        op = "cad.mirror_solid" if mirror else "cad.thicken"
        tool = Tool(op, "cad", "按授权平面镜像左侧实体" if mirror else "将已确认的平直设计面单侧加厚",
                    writes=True, version=fingerprint(["slab-v3", asdict(rule), str(workspace.root)]),
                    inputs=("surface:role", "parent:observed_id" if mirror else "thickness:mm"),
                    outputs=("artifact:observed_id", "readback"), requires=(rule.source, rule.surface),
                    checks=("体积", "外表面积", "对面最小距离", "实体范围", "保护面"),
                    effect="独立实体副本", recovery="复核上游、实体和已保存副本，禁止重复建模")
        entries.append(Binding(tool, apply,
                               validate=partial(validate, workspace=workspace, rule=rule, mirror=mirror),
                               query=query,
                               unavailable=workspace.source.unavailable, roles=(rule.surface,), planned_trial=True,
                               parent_tool="cad.thicken" if mirror else "", report_root=str(workspace.root)))
    return tuple(entries)
