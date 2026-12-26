"""Native V5 extract and join features. Geometry stays local to one bound document."""
from functools import partial
from math import isclose

from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import free_loop, same_boundary, same_surface
from ai_cad.operators.geometry.roles import resolve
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
    return {role: signature(doc, feature(workspace.source, doc, role)) for role in workspace.protected}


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
    source = feature(workspace.source, doc, args["surface"])
    loop = []
    if command["tool"] == "cad.fill":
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
    return {"surface": measure(doc, shape), "protected": original, "expected_mm2": expected, "loop": loop}


def inspect(doc, command, initial, *, workspace):
    result = measure(doc, created(doc, fingerprint(command)))
    protected = protections(workspace, doc)
    unchanged = all(same_surface(row, protected[k]) for k, row in initial["protected"].items())
    before = initial["surface"]
    same = (same_surface(result, before) and all(result[k] == before[k] for k in ("feature", "faces", "shared")))
    area = None if initial["expected_mm2"] is None else isclose(
        result["area_mm2"], initial["expected_mm2"], rel_tol=1e-9, abs_tol=1e-6)
    if command["tool"] == "cad.fill":
        edges = topology(doc, created(doc, fingerprint(command)))["edges"]
        connected = result["faces"] == 1 and same_boundary(initial["loop"], edges)
    else:
        connected = result["faces"] == 1 if command["tool"] == "cad.extract" else result["shared"] > 0
    return {"surface": result, "protected": protected, "protected_unchanged": unchanged,
            "reopened_consistent": same, "area_matches": area, "topology_matches": connected,
            "passed": unchanged and same and area is not False and connected}


def apply(workspace, command):
    return workspace.apply(command, build=partial(construct, workspace=workspace),
                           inspect=partial(inspect, workspace=workspace))
