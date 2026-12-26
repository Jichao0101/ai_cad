"""Native V5 associative surface features. Geometry stays local to one bound document."""
from functools import partial
from math import isclose

from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import PLANES, extrapolation_edge, free_loop, same_boundary, same_surface
from ai_cad.operators.geometry.roles import resolve
from ai_cad.operators.geometry.zone import ZoneRule
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.seam import merged, sampled_seam, target_loop
from ai_cad.operators.geometry.stitch import verify_stitch
from .geometry import _key, _search, matching_surfaces, signature, topology
from .inventory import describe


def name(key):
    return "Candidate_" + key[:24]


def created(doc, key):
    row, = matching_surfaces(doc, name(key), (name(key),))
    return row[2]


def feature(source, doc, role):
    rule, = (r for r in source.roles if r.role == role)
    choices = list(source._candidates(doc, rule))
    decision = resolve(rule, [row for row, _ in choices])
    if decision["status"] != "observed":
        raise ValueError("Ambiguous construction role")
    return next(obj for row, obj in choices if row["ref"] == decision["selected"])


def protections(workspace, doc):
    records = {}
    for role in workspace.protected:
        obj = feature(workspace.source, doc, role)
        records[role] = {**signature(doc, obj), **topology(doc, obj)}
    return records


def measure(doc, shape):
    observed = topology(doc, shape)
    return {**signature(doc, shape), "faces": len(observed["faces"]),
            "shared": sum(e["kind"] == "shared" for e in observed["edges"]),
            "feature": describe(shape)}


def construct(doc, command, guard, *, workspace):
    part = doc.Part
    ref, factory = part.CreateReferenceFromObject, part.HybridShapeFactory
    args, key = command["args"], fingerprint(command)
    original = protections(workspace, doc)
    seam = workspace.seam
    regional = seam and command["tool"] in ("cad.fill", "cad.stitch") and seam.region == args.get("surface")
    targets = []
    if seam:
        supports = {role: feature(workspace.source, doc, role) for role in seam.supports}
        maps = {role: topology(doc, obj) for role, obj in supports.items()}
        targets = target_loop(seam, maps)
    source = feature(workspace.source, doc, args["surface"]) if "surface" in args and not regional else None
    loop, base_area = [], None
    if command["tool"] == "cad.extrapolate":
        extrapolation_edge(topology(doc, source), args["edge"])
        boundary, = (r for _, r in _search(doc, source, "Edge") if _key(r.DisplayName) == args["edge"])
        base_area = signature(doc, source)["area_mm2"]
        expected = None
        guard()
        shape = factory.AddNewExtrapolLength(boundary, ref(source), float(args["length"]))
        shape.SetAssemble(True)
    elif command["tool"] == "cad.split":
        upstream = created(doc, args["parent"])
        base_area = signature(doc, upstream)["area_mm2"]
        plane, orientation = PLANES[args["cutter"]]
        cutter = getattr(part.OriginElements, plane)
        expected = None
        guard()
        shape = factory.AddNewHybridSplit(ref(upstream), ref(cutter), orientation)
    elif command["tool"] == "cad.fill":
        if regional:
            loop = free_loop(merged(maps), args["edges"])
            if isinstance(seam, ZoneRule) and [e["id"] for e in loop] != [e["id"] for e in targets]:
                raise ValueError("Selected boundary changed before construction")
            refs = {_key(r.DisplayName): r for item in supports.values() for _, r in _search(doc, item, "Edge")}
        else:
            loop = free_loop(topology(doc, source), args["edges"])
            refs = {_key(r.DisplayName): r for _, r in _search(doc, source, "Edge")}
        bounds = [refs[e["id"]] for e in loop]
        expected = None
        guard()
        shape = factory.AddNewFill()
        for bound in bounds:
            shape.AddBound(bound)
        shape.Continuity = 0
    elif command["tool"] == "cad.extract":
        face, = (r for _, r in _search(doc, source, "Face") if _key(r.DisplayName) == args["face"])
        expected = float(doc.GetWorkbench("SPAWorkbench").GetMeasurable(face).Area) * 1e6
        guard()
        shape = factory.AddNewExtract(face)
        shape.PropagationType = 3
        shape.ComplementaryExtract = False
        shape.IsFederated = False
    elif command["tool"] == "cad.stitch":
        upstream = created(doc, args["parent"])
        boundary = topology(doc, upstream)
        if (not regional or len(boundary["faces"]) != 1
                or any(len(row["faces"]) != 1 for row in maps.values())
                or set(supports) != {e["role"] for e in targets}
                or not same_boundary(targets, boundary["edges"])):
            raise ValueError("Expected a single patch matching the verified supports")
        original["parent:" + args["parent"]] = {**signature(doc, upstream), **boundary}
        expected = sum(row["area_mm2"] for row in boundary["faces"])
        expected += sum(original[role]["area_mm2"] for role in supports)
        first, *others = supports.values()
        guard()
        shape = factory.AddNewJoin(ref(upstream), ref(first))
        for other in others:
            guard()
            shape.AddElement(ref(other))
        shape.SetConnex(True)
        shape.SetSimplify(False)
    elif command["tool"] == "cad.join":
        upstream = created(doc, args["parent"])
        expected = sum(signature(doc, obj)["area_mm2"] for obj in (source, upstream))
        guard()
        shape = factory.AddNewJoin(ref(upstream), ref(source))
    else:
        raise ValueError("Unsupported operation")
    guard()
    group = part.HybridBodies.Add()
    group.Name = name(key)
    group.AppendHybridShape(shape)
    shape.Name = name(key)
    part.UpdateObject(shape)
    part.Update()
    return {"surface": measure(doc, shape), "protected": original, "expected_mm2": expected,
            "base_area_mm2": base_area, "loop": loop, "target_seam": targets}


def inspect(doc, command, initial, *, workspace):
    shape = created(doc, fingerprint(command))
    result = measure(doc, shape)
    protected = protections(workspace, doc)
    stitch = command["tool"] == "cad.stitch"
    if stitch:
        parent = command["args"]["parent"]
        patch = created(doc, parent)
        protected["parent:" + parent] = {**signature(doc, patch), **topology(doc, patch)}
    audit = compare_protected(initial["protected"], protected)
    unchanged = all(item["passed"] for item in audit.values())
    before = initial["surface"]
    same = (same_surface(result, before) and all(result[k] == before[k] for k in ("feature", "faces", "shared")))
    area = None if initial["expected_mm2"] is None else isclose(
        result["area_mm2"], initial["expected_mm2"], rel_tol=1e-9, abs_tol=1e-6)
    settings = {}
    if command["tool"] == "cad.extrapolate":
        settings = {"length_mm": float(shape.Length.Value), "assembled": bool(shape.IsAssemble())}
        area = result["area_mm2"] > initial["base_area_mm2"]
        connected = settings["assembled"] and isclose(settings["length_mm"], command["args"]["length"], abs_tol=1e-6)
    elif command["tool"] == "cad.split":
        settings = {"orientation": int(shape.Orientation)}
        area = 0 < result["area_mm2"] < initial["base_area_mm2"]
        connected = settings["orientation"] == PLANES[command["args"]["cutter"]][1]
    elif command["tool"] == "cad.fill":
        edges = topology(doc, shape)["edges"]
        connected = result["faces"] == 1 and same_boundary(initial["loop"], edges)
    else:
        connected = result["faces"] == 1 if command["tool"] == "cad.extract" else result["shared"] > 0
    checks = {"protected_regions": audit, "surface": result, "settings": settings, "protected": protected, "protected_unchanged": unchanged,
            "reopened_consistent": same, "area_matches": area, "topology_matches": connected,
            "passed": unchanged and same and area is not False and connected}
    if workspace.seam:
        supports = {role: protected[role] for role in workspace.seam.supports}
        original = initial["target_seam"]
        checks["reference_unchanged"] = same_boundary(original, target_loop(workspace.seam, supports))
        measured = topology(doc, shape)
        if stitch:
            checks["seam"] = verify_stitch(workspace.seam, original, protected["parent:" + parent],
                                             supports, measured)
            checks["topology_matches"] &= checks["seam"]["passed"]
        else:
            actual = [e for e in measured["edges"] if e["kind"] == "free"]
            checks["seam"] = sampled_seam(workspace.seam, original, actual)
        checks["passed"] &= checks["reference_unchanged"] and checks["seam"]["passed"]
    return checks


def apply(workspace, command):
    return workspace.apply(command, build=partial(construct, workspace=workspace),
                           inspect=partial(inspect, workspace=workspace))
