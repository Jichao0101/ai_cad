"""Bind a single declared pair ordering, column and normal convention to each trial."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia import symmetry
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.symmetry import unit


def validate(task, args, history, *, workspace, full):
    source = workspace.source
    if (not history or task.document != source.document or task.session != str(source.pid)
            or task.input_version != source.version or args.get("input_version") != source.version):
        raise ValueError("Missing or stale basis")
    row = history[-1]
    result = row["result"]
    if not full:
        if (set(args) != {"input_version"} or row["tool"] != "cad.symmetry_inputs"
                or result.get("version") != source.version or result.get("document") != source.document
                or result.get("status") != "observed" or not result.get("basis")):
            raise ValueError("Missing point pairs")
    elif (set(args) != {"input_version", "parent"} or row["tool"] != "cad.pair_midpoints"
          or result.get("status") != "trial_ready" or result.get("artifact") != args["parent"]
          or workspace.lookup(args["parent"])[1] != result):
        raise ValueError("Missing verified midpoint parent")


def symmetry_trials(workspace, positive):
    source = workspace.source
    positive = tuple(unit(positive))
    roles = symmetry.ROLES
    if (set(roles) != {r.role for r in source.roles} or set(roles) != set(workspace.protected)
            or any(r.area_mm2 or r.center_mm for r in source.roles)):
        raise ValueError("Expected four points and one column")
    version = fingerprint(["pairs-v1", source.version, positive, [asdict(r) for r in source.roles],
                           str(workspace.root)])
    read = Tool("cad.symmetry_inputs", "cad", "测量两对特征点及管柱线，检查共同垂直平分面",
                outputs=("basis",), version=version, checks=("点对镜像残差", "管柱共面", "构造线独立"))
    entries = [Binding(read, partial(symmetry.observe, source, positive), unavailable=source.unavailable,
                       roles=roles)]
    for full in (False, True):
        tool = Tool("cad.symmetry_plane" if full else "cad.pair_midpoints", "cad",
                    "用中点连线与管柱线建立关联平面" if full else "连接点对并构造两个关联中点",
                    writes=True, version=version, inputs=("parent:observed_id",) if full else (),
                    outputs=("artifact:observed_id", "readback"), effect="独立基准副本",
                    requires=("中点副本" if full else "已测量点对和管柱线",),
                    checks=("点对及管柱保持", "保存重开", "平面父项与方向" if full else "中点位置"),
                    recovery="核对已保存副本，效果不明时隔离")
        params = dict(source=source, positive=positive, full=full)
        inspect = partial(symmetry.inspect, **params)
        entries.append(Binding(tool, partial(workspace.apply, build=partial(symmetry.build, **params),
                                             inspect=inspect),
                               validate=partial(validate, workspace=workspace, full=full),
                               query=partial(workspace.reconcile, inspect=inspect),
                               unavailable=source.unavailable, roles=roles, planned_trial=True,
                               parent_tool="cad.pair_midpoints" if full else "", report_root=str(workspace.root)))
    return tuple(entries)
