"""Only expose the monotone negative-Y route after verifying the local frame."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia import rim_chain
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
                writes=True, version=fingerprint(["rim-v1", asdict(role), src.version, str(workspace.root)]),
                effect="独立半圈副本", recovery="歧义时停止，复核保存结果")
    inspect = partial(rim_chain.inspect, workspace=workspace, role=role)
    build = partial(rim_chain.build, workspace=workspace, role=role)
    return Binding(tool, partial(workspace.apply, build=build, inspect=inspect),
                   validate=partial(validate, workspace=workspace, role=role, parent_tool="cad.local_axes"),
                   query=partial(workspace.reconcile, inspect=inspect), unavailable=src.unavailable,
                   roles=(role.role,), planned_trial=True, parent_tool="cad.local_axes",
                   report_root=str(workspace.root))
