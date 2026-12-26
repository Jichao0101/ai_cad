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
from ai_cad.bootstrap.rim_chain import continuous_trim, half_rim, material_sources, placement_trial, section_trials, station_trials, twelve_material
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


ROUTE = (("gap", "cad.projected_gap"), ("origin", "cad.local_origin"), ("axes", "cad.local_axes"),
         ("rim", "cad.half_rim"), ("crossings", "cad.rim_crossings"), ("stations", "cad.rim_stations"),
         ("trim", "cad.rim_trim"), ("sections", "cad.rim_sections"))
STOPS = {"": "gap", "frame": "axes", "rim": "rim", "stations": "stations", "trim": "trim", "sections": "sections"}
CASES = ("g3", "editable", "g3_placement", "g3_sources", "g3_material", *(side + ("_"+k if k else "") for side in ("near", "far") for k in STOPS))


# Frozen comparison inputs from g3-derived-centers.json. Never offered by normal tasks.
COMPARISON = {"twelve_u": -166.5, "twelve_v": 97., "nine_height": 97., "six_height": 97., "seam_drop": 0.}


V42 = {"leather": 1.2, "mat": 2., "foam": 3.}


def plan(request, *, route, placement=False, sources=False, material=False):
    result = decide(request)
    if "plan" in result:
        result["plan"].append(dict(id="offset", tool="cad.reference_plane", expect="artifact",
                                   args={"parent": {"from": "plane", "field": "artifact"},
                                         "offset": {"parameter": "test_offset"}}))
        previous = "offset"
        for step, tool in route:
            result["plan"].append(dict(id=step, tool=tool, expect="artifact",
                                       args={"parent": {"from": previous, "field": "artifact"},
                                             "surface": "skin"}))
            previous = step
        if placement:
            args = {k: {"parameter": k} for k in COMPARISON}
            args.update(parent={"from": "sections", "field": "artifact"}, surface="skin")
            result["plan"].append(dict(id="placement", tool="cad.rim_placement", expect="artifact", args=args))
            if sources:
                result["plan"].append(dict(id="sources", tool="cad.section_sources", expect="artifact",
                                           args={"parent": {"from": "placement", "field": "artifact"},
                                                 "surface": "skin"}))
                if material:
                    layers = {k: {"parameter": k} for k in V42}
                    layers.update(parent={"from": "sources", "field": "artifact"}, surface="skin")
                    result["plan"].append(dict(id="material", tool="cad.twelve_material", expect="artifact",
                                               args=layers))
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
    material = case == "g3_material"
    sources = material or case == "g3_sources"
    placement = sources or case == "g3_placement"
    side, _, stage = ("near_sections" if placement else case).partition("_")
    projection = side in ("near", "far")
    route = ROUTE[:1+list(dict(ROUTE)).index(STOPS[stage])] if projection else ()
    steps = dict(route)
    frame, rim, stations = (key in steps for key in ("axes", "rim", "stations"))
    if case == "g3" or projection:
        path = folder / "g3-basis" / "design.CATPart"
        labels = [f"左侧特征点{i}" for i in (1, 3, 2, 4)] + ["管柱轴线"]
        roles = tuple(Role(k, v, ("B00_DesignInputs",)) for k, v in zip(ROLES, labels, strict=True))
        source = Source(pid, exe, "G3-B00", path, FILES["design.CATPart"], roles)
        # Two locked test stations only. The plan sees the task parameter name.
        offset = -311.38823782526526 if side == "far" else -300.
    else:
        path = root / ("fixture-" + uuid4().hex + ".CATPart")
        fixture(pid, exe, path)
        roles = tuple(Role(k, k, ("Editable",)) for k in ROLES)
        source = Source(pid, exe, "editable-fixture", path, digest(path), roles)
        offset = 30.
    work = root / "components"
    work.mkdir()
    workspace = Workspace(source, work, ROLES)
    model = Binding(Tool("model.decide", "model", "controlled downstream test"), partial(plan, route=route, placement=placement, sources=sources, material=material))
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
        if "trim" in steps:
            ops.append(continuous_trim(extended))
        if "sections" in steps:
            ops.append(section_trials(extended))
        if placement:
            ops.append(placement_trial(extended, explicit_center=True))
        if sources:
            ops.append(material_sources(extended))
        if material:
            ops.append(twelve_material(extended))
    app = assemble(model, observe, *ops, root=root/"run", revision=digest(Path(__file__)),
                   trial_tools={op.tool.name for op in ops})
    param = Parameter("test_offset", source.version, "cad.reference_plane", "offset", "mm", "trial",
                      dict(actor="controlled", authorization=case+" test only", value=offset))
    extra = tuple(Parameter(k, source.version, "cad.rim_placement", k, "mm", "trial",
                            dict(actor="controlled", authorization="G3 historical comparison only", value=v))
                  for k, v in COMPARISON.items()) if placement else ()
    if material:
        extra += tuple(Parameter(k, source.version, "cad.twelve_material", k, "mm", "trial",
                                 dict(actor="controlled", authorization="G3 V42 comparison only", value=v))
                       for k, v in V42.items())
    task = Task("对称基准下游引用试验", source.version, frozenset(b.tool.name for b in (model, observe, *ops)),
                max(14, len(ops)+8), str(pid), source.document, (param, *extra))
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
        field = {"sections": "extrema", "trim": "guides", "stations": "stations"}[stage]
        if material:
            print(key, r["readback"]["total_mm"], r["readback"]["flipped"])
        elif sources:
            print(key, list(r["readback"]["curves"]))
        else:
            print(key, r["readback"]["targets_uv_mm" if placement else field])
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
    parser.add_argument("--case", choices=CASES, required=True)
    args = parser.parse_args()
    run(args.pid, args.exe.resolve(strict=True), args.case)
