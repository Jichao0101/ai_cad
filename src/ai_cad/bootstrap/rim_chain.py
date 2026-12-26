"""Only expose the monotone negative-Y route after verifying the local frame."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia import rim_chain, rim_stations, rim_trim, rim_sections, rim_placement, section_roles, material_offset
from ai_cad.operators.geometry.material_offset import LAYERS, thickness
from ai_cad.operators.geometry.rim_placement import HEIGHTS, OVERRIDE, position
from ai_cad.backends.catia.symmetry import ROLES
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from .projected_gap import validate


def half_rim(workspace):
    src = workspace.source
    role, = [r for r in src.roles if r.role not in ROLES]
    if not role.groups or set(workspace.protected) != {*ROLES, role.role}:
        raise ValueError("Missing frame or skin")
    tool = Tool("cad.half_rim", "cad", "从当前 A 面提取经九点的连续半圈",
                inputs=("surface:role", "parent:observed_id"), outputs=("artifact:observed_id", "readback"),
                requires=("局部负 Y 半圈", "局部 X 单调", "端点位于对称面"),
                checks=("唯一最小轴向偏差路径", "端点方向", "九点距离", "约束数量", "保存重开"),
                writes=True, version=fingerprint(["rim-v2", asdict(role), src.version, str(workspace.root)]),
                effect="独立半圈副本", recovery="歧义时停止，复核保存结果")
    inspect = partial(rim_chain.inspect, workspace=workspace, role=role)
    build = partial(rim_chain.build, workspace=workspace, role=role)
    return Binding(tool, partial(workspace.apply, build=build, inspect=inspect),
                   validate=partial(validate, workspace=workspace, role=role, parent_tool="cad.local_axes"),
                   query=partial(workspace.reconcile, inspect=inspect), unavailable=src.unavailable,
                   roles=(role.role,), planned_trial=True, parent_tool="cad.local_axes",
                   report_root=str(workspace.root))


def station_trials(workspace):
    source = workspace.source
    role, = [r for r in source.roles if r.role not in ROLES]
    if not role.groups or set(workspace.protected) != {*ROLES, role.role}:
        raise ValueError("Missing rim supports")
    version = fingerprint(["rim-stations-v1", asdict(role), source.version, str(workspace.root)])
    entries = []
    for stations, name, parent in ((False, "cad.rim_crossings", "cad.half_rim"),
                                   (True, "cad.rim_stations", "cad.rim_crossings")):
        tool = Tool(name, "cad", "求十二、九、六点局部站位" if stations else "分别外推半圈两端至越过对称面",
                    inputs=("surface:role", "parent:observed_id"), outputs=("artifact:observed_id", "readback"),
                    requires=(parent, "已定向局部负 Y 半圈"), writes=True, version=version,
                    checks=("截面残差", "有向半径", "九点极值", "站位顺序") if stations
                    else ("半程越界", "整程越界", "对端不动", "弧长增量"),
                    effect="独立引导线副本", recovery="检查保存回执，禁止重复添加特征")
        params = dict(workspace=workspace, role=role, stations=stations)
        inspect = partial(rim_stations.inspect, **params)
        entries.append(Binding(tool, partial(workspace.apply, build=partial(rim_stations.build, **params),
                                             inspect=inspect),
                               validate=partial(validate, workspace=workspace, role=role, parent_tool=parent),
                               query=partial(workspace.reconcile, inspect=inspect), unavailable=source.unavailable,
                               roles=(role.role,), planned_trial=True, parent_tool=parent,
                               report_root=str(workspace.root)))
    return tuple(entries)


def continuous_trim(workspace):
    return downstream(workspace, rim_trim, "cad.rim_trim", "cad.rim_stations",
                      "按整体连续半圈站位分割三段引导线", "整体连续半圈",
                      ("站位", "切口顺序", "保留侧", "弧长", "保存重开"), "rim-trim-v1")


def section_trials(workspace):
    return downstream(workspace, rim_sections, "cad.rim_sections", "cad.rim_trim",
                      "求 A 面截线、三站外侧极值并识别十二点中心", "三段引导线及对应站位",
                      ("基准面方向", "站位到引导线距离", "唯一外侧极值", "十二点闭环及中心依据", "保存重开"), "rim-sections-v2")


def placement_trial(workspace, *, explicit_center=False):
    fields = OVERRIDE + HEIGHTS if explicit_center else HEIGHTS
    return downstream(workspace, rim_placement, "cad.rim_placement", "cad.rim_sections",
                      "轮圈三站截面中心定位", "截线与极值", ("中心来源", "向内解", "轴系引用", "重开坐标"),
                      "rim-placement-v1", fields)


def material_sources(workspace):
    return downstream(workspace, section_roles, "cad.section_sources", "cad.rim_placement",
                      "按截线闭环地标提取两端材料参考边", "已核对的三站定位点",
                      ("外侧极值接点", "截面轮廓顺序", "独立引用", "保存重开"), "material-edges-v1")


def twelve_material(workspace):
    return downstream(workspace, material_offset, "cad.twelve_material", "cad.section_sources",
                      "按十二点三层厚度向截面中心偏置", "五条关联参考边和十二点定位点",
                      ("材料分层", "最近点对方向", "最小距离", "保存重开"), "twelve-material-v1", LAYERS)


def validate_rim(task, args, history, *, workspace, role, parent_tool, fields):
    validate(task, {k: v for k, v in args.items() if k not in fields}, history,
             workspace=workspace, role=role, parent_tool=parent_tool)
    if fields:
        if not set(fields) <= args.keys():
            raise ValueError("Missing placement values")
        values = {k: args[k] for k in fields}
        if fields == LAYERS:
            thickness(values)
        else:
            position(history[-1]["result"]["readback"], values)


def downstream(workspace, backend, name, parent, description, prerequisite, checks, revision, fields=()):
    source = workspace.source
    role, = [r for r in source.roles if r.role not in ROLES]
    if not role.groups or set(workspace.protected) != {*ROLES, role.role}:
        raise ValueError("Missing rim supports")
    tool = Tool(name, "cad", description,
                inputs=("surface:role", "parent:observed_id", *(key+":mm" for key in fields)),
                outputs=("artifact:observed_id", "readback"), requires=(parent, prerequisite), writes=True,
                version=fingerprint([revision, *fields, asdict(role), source.version, str(workspace.root)]),
                checks=checks, effect="独立轮圈副本", recovery="核对副本和回执，禁止重复构造")
    inspect = partial(backend.inspect, workspace=workspace, role=role)
    build = partial(backend.build, workspace=workspace, role=role)
    return Binding(tool, partial(workspace.apply, build=build, inspect=inspect),
                   validate=partial(validate_rim, workspace=workspace, role=role, parent_tool=parent, fields=fields),
                   query=partial(workspace.reconcile, inspect=inspect), unavailable=source.unavailable,
                   roles=(role.role,), planned_trial=True, parent_tool=parent, report_root=str(workspace.root))
