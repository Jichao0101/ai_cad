"""Only a sealed symmetry result can supply the search-plane support."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia import reference_plane as plane
from ai_cad.backends.catia.symmetry import ROLES
from ai_cad.contracts import Tool
from ai_cad.contracts.parameter import number
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.symmetry import MM, unit


def validate(task, args, history, *, workspace):
    src = workspace.source
    if (not history or set(args) != {"parent", "offset", "input_version"}
            or (task.document, task.session, task.input_version) != (src.document, str(src.pid), src.version)
            or args["input_version"] != src.version or not number(args["offset"])
            or abs(args["offset"]) <= MM):
        raise ValueError("Invalid reference plane input")
    row = history[-1]
    receipt = row["result"]
    if (row["tool"] != "cad.symmetry_plane" or receipt.get("status") != "trial_ready"
            or receipt.get("artifact") != args["parent"] or workspace.lookup(args["parent"])[1] != receipt):
        raise ValueError("Reference plane needs a verified symmetry plane")


def reference_plane(workspace, positive):
    source = workspace.source
    positive = tuple(unit(positive))
    if set(workspace.protected) != set(ROLES) or {r.role for r in source.roles} != set(ROLES):
        raise ValueError("Missing datum bindings")
    version = fingerprint(["signed-offset-v1", source.version, positive, str(workspace.root),
                           [asdict(r) for r in source.roles]])
    tool = Tool("cad.reference_plane", "cad", "沿对称面的约定正法向按有符号距离建立辅助面",
                writes=True, version=version, inputs=("parent:observed_id", "offset:mm"),
                outputs=("artifact:observed_id", "readback"), requires=("关联对称面",),
                checks=("有符号距离", "平行性", "上游点对和管柱", "保存重开"),
                effect="独立辅助面副本", recovery="只读复核已有产物")
    inspect = partial(plane.inspect, source=source, positive=positive)
    build = partial(plane.build, source=source, positive=positive)
    return Binding(tool, partial(workspace.apply, build=build, inspect=inspect),
                   validate=partial(validate, workspace=workspace),
                   query=partial(workspace.reconcile, inspect=inspect), unavailable=source.unavailable,
                   roles=ROLES, planned_trial=True, parent_tool="cad.symmetry_plane", report_root=str(workspace.root))
