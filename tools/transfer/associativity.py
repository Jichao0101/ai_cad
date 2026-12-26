"""Separate a locked G3 downstream check from an editable synthetic displacement trial."""
from argparse import ArgumentParser
from dataclasses import replace
from functools import partial
from math import dist
from pathlib import Path
import stat
from uuid import uuid4

from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.reference_plane import read
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.symmetry import ROLES
from ai_cad.backends.catia.workspace import Workspace, clone, edit_copy
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.projected_gap import frame_trials, projected_gap
from ai_cad.bootstrap.rim_chain import half_rim, station_trials
from ai_cad.bootstrap.reference_plane import reference_plane
from ai_cad.bootstrap.symmetry import symmetry_trials
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.symmetry import MM, delta, sumprod
from tools.evaluation.frozen import exclusive
from .basis import FILES, POSITIVE, decide

POINTS = dict(first_a=(5., -4., 8.), first_b=(5., 4., 8.), second_a=(5., -6., -3.),
              second_b=(5., 6., -3.), start=(-10., 0., 0.), end=(10., 0., 0.))


def fixture(pid, exe, path):
    app = connect(pid, exe)
    doc = app.Documents.Add("Part")
    part = doc.Part
    group = part.HybridBodies.Add()
    group.Name = "Editable"
    ref = part.CreateReferenceFromObject
    factory = part.HybridShapeFactory
    points = {}
    for name, xyz in POINTS.items():
        point = factory.AddNewPointCoord(*xyz)
        point.Name = name
        group.AppendHybridShape(point)
        part.UpdateObject(point)
        points[name] = point
    column = factory.AddNewLinePtPt(ref(points["start"]), ref(points["end"]))
    column.Name = "column"
    group.AppendHybridShape(column)
    part.Update()
    if path.exists() or app.ActiveDocument.Name != doc.Name:
        raise RuntimeError("Fixture identity changed")
    doc.SaveAs(str(path))
    if not doc.Saved or Path(doc.FullName).resolve() != path:
        raise RuntimeError("Unknown fixture state")
    doc.Close()
    path.chmod(stat.S_IREAD)


def plan(request, *, projection=False, frame=False, rim=False, stations=False):
    result = decide(request)
    if "plan" in result:
        result["plan"].append(dict(id="offset", tool="cad.reference_plane", expect="artifact",
                                   args={"parent": {"from": "plane", "field": "artifact"},
                                         "offset": {"parameter": "test_offset"}}))
        if projection:
            result["plan"].append(dict(id="gap", tool="cad.projected_gap", expect="artifact",
                                       args={"parent": {"from": "offset", "field": "artifact"},
                                             "surface": "skin"}))
            if frame:
                for step, previous in (("origin", "gap"), ("axes", "origin")):
                    result["plan"].append(dict(id=step, tool="cad.local_"+step, expect="artifact",
                                               args={"parent": {"from": previous, "field": "artifact"},
                                                     "surface": "skin"}))
                if rim:
                    result["plan"].append(dict(id="rim", tool="cad.half_rim", expect="artifact",
                                               args={"parent": {"from": "axes", "field": "artifact"},
                                                     "surface": "skin"}))
    if stations and "plan" in result:
        for step, previous in (("crossings", "rim"), ("stations", "crossings")):
            result["plan"].append(dict(id=step, tool="cad.rim_"+step, expect="artifact",
                                       args={"parent": {"from": previous, "field": "artifact"},
                                             "surface": "skin"}))
    return result


def check_shift(before, after, shift):
    a, b = before["symmetry"], after["symmetry"]
    points = [dist(delta(q, p), [0, shift, 0]) for field in ("points_mm", "midpoints_mm")
              for p, q in zip(a["basis"][field], b["basis"][field], strict=True)]
    travel = sumprod(delta(after["point_mm"], before["point_mm"]), POSITIVE)
    if (not before["passed"] or not after["passed"] or max(points) > MM or abs(travel-shift) > MM
            or a["parents"] != b["parents"] or abs(after["signed_distance_mm"]-before["signed_distance_mm"]) > MM):
        raise ValueError("Associative motion not verified")
    return travel


def move_fixture(source, base, receipt, offset):
    if source.document != "editable-fixture" or source.copy.parent != base.parent.parent:
        raise ValueError("Only generated fixture copies are editable")
    path = base.with_name("translated-" + uuid4().hex + ".CATPart")
    clone(base, path, receipt["version"])
    with edit_copy(source, path, receipt["version"]) as (doc, guard):
        part = doc.Part
        shapes = part.HybridBodies.Item("Editable").HybridShapes
        for name, xyz in POINTS.items():
            guard()
            point = shapes.Item(name)
            if abs(point.Y.Value-xyz[1]) > MM:
                raise ValueError("Unexpected source point")
            point.Y.Value = xyz[1]+5
        guard()
        part.Update()
        changed = read(doc, source, POSITIVE, offset)
        check_shift(receipt["readback"], changed, 5)
    with open_readonly(connect(source.pid, source.exe), path) as doc:
        final = read(doc, source, POSITIVE, offset)
    travel = check_shift(receipt["readback"], final, 5)
    if digest(base) != receipt["version"]:
        raise RuntimeError("Parent changed")
    return dict(travel_mm=travel, after=final, file=path.name, sha256=digest(path))


def run(pid, exe, case):
    folder = Path("runs/p7-evaluation").resolve(strict=True)
    root = folder / uuid4().hex
    root.mkdir()
    print(root, flush=True)
    stations = case in ("near_stations", "far_stations")
    rim = stations or case in ("near_rim", "far_rim")
    frame = rim or case in ("near_frame", "far_frame")
    projection = frame or case in ("near", "far")
    if case == "g3" or projection:
        path = folder / "g3-basis" / "design.CATPart"
        labels = [f"左侧特征点{i}" for i in (1, 3, 2, 4)] + ["管柱轴线"]
        roles = tuple(Role(k, v, ("B00_DesignInputs",)) for k, v in zip(ROLES, labels, strict=True))
        source = Source(pid, exe, "G3-B00", path, FILES["design.CATPart"], roles)
        # Two locked test stations only. The plan sees the task parameter name.
        offset = -311.38823782526526 if case in ("far", "far_frame", "far_rim", "far_stations") else -300.
    else:
        path = root / ("fixture-" + uuid4().hex + ".CATPart")
        fixture(pid, exe, path)
        roles = tuple(Role(k, k, ("Editable",)) for k in ROLES)
        source = Source(pid, exe, "editable-fixture", path, digest(path), roles)
        offset = 30.
    work = root / "components"
    work.mkdir()
    workspace = Workspace(source, work, ROLES)
    model = Binding(Tool("model.decide", "model", "controlled downstream test"), partial(plan, projection=projection, frame=frame, rim=rim, stations=stations))
    observe, *ops = symmetry_trials(workspace, POSITIVE)
    ops.append(reference_plane(workspace, POSITIVE))
    if projection:
        skin = Role("skin", "A面", ("B00_DesignInputs",))
        bound = replace(source, roles=(*source.roles, skin))
        extended = replace(workspace, source=bound, protected=(*ROLES, skin.role))
        ops.append(projected_gap(extended, POSITIVE))
        if frame:
            ops.extend(frame_trials(extended, POSITIVE))
            if rim:
                ops.append(half_rim(extended))
                if stations:
                    ops.extend(station_trials(extended))
    app = assemble(model, observe, *ops, root=root/"run", revision=digest(Path(__file__)),
                   trial_tools={op.tool.name for op in ops})
    param = Parameter("test_offset", source.version, "cad.reference_plane", "offset", "mm", "trial",
                      dict(actor="controlled", authorization=case+" test only", value=offset))
    task = Task("对称基准下游引用试验", source.version, frozenset(b.tool.name for b in (model, observe, *ops)),
                max(14, len(ops)+8), str(pid), source.document, (param,))
    key = app.create(task)
    view = app.advance(key)
    exclusive(root/"readback.json", dict(case=case, task=key, state=view, controlled=True))
    rows = view["observations"]
    if view["outcome"] != "review" or len(rows) != 1+len(ops):
        raise ValueError("Incomplete trial: "+view["outcome"])
    parent = source.version
    for row, op in zip(rows[1:], ops, strict=True):
        r = row["result"]
        if row["tool"] != op.tool.name or r["status"] != "trial_ready" or r["parent_version"] != parent:
            raise ValueError("Broken chain")
        base, saved = workspace.lookup(r["artifact"])
        if r != saved:
            raise ValueError("Changed receipt")
        parent = r["version"]
    app.report_path(key)
    if stations:
        print(key, r["readback"]["stations"])
        source.verify()
        return
    if rim:
        print(key, r["readback"]["curve_mm"], r["readback"]["constraint_count"], r["readback"]["seed_gap_mm"])
        source.verify()
        return
    if frame:
        print(key, r["readback"]["origin_mm"], r["readback"]["references"], flush=True)
    else:
        print(key, r["readback"]["signed_distance_mm"], flush=True)
    if projection:
        result = r["readback"]["gap"] if frame else r["readback"]
        print(result["minimum_distance_mm"], result["surface_point_mm"], result["maximum_residual_mm"])
    if case == "editable":
        moved = move_fixture(source, base, r, offset)
        exclusive(root/"movement.json", moved)
        print("Shift", moved["travel_mm"])
    source.verify()


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--case", choices=("g3", "editable", "near", "far", "near_frame", "far_frame", "near_rim", "far_rim", "near_stations", "far_stations"), required=True)
    args = parser.parse_args()
    run(args.pid, args.exe.resolve(strict=True), args.case)
