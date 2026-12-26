"""One V5 feature per isolated trial. Re-evaluate the measured geometry after reopening."""
from functools import partial

from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.protection import compare_protected
from .construction import created, feature, name, protections
from .geometry import _key, _search, signature, topology


def sample(doc, obj):
    return {**signature(doc, obj), **topology(doc, obj)}


def snapshot(workspace, doc, args):
    rows = protections(workspace, doc)
    if "parent" in args:
        rows["parent"] = sample(doc, created(doc, args["parent"]))
    return rows


def build(doc, command, guard, *, workspace, policy):
    part = doc.Part
    ref, factory = part.CreateReferenceFromObject, part.HybridShapeFactory
    args = command["args"]
    before = snapshot(workspace, doc, args)
    rule = policy.geometry(command, before)
    op = command["tool"]
    label = name(fingerprint(command))
    guard()
    group = part.HybridBodies.Add()
    group.Name = label

    def add(obj, key):
        guard()
        group.AppendHybridShape(obj)
        obj.Name = key
        part.UpdateObject(obj)
        return obj

    if op == "cad.trim_strip":
        source = feature(workspace.source, doc, rule["spoke"])
        refs = []
        for i, coords in enumerate(policy.plane(rule)):
            guard()
            refs.append(ref(add(factory.AddNewPointCoord(*coords), label + "_p" + str(i))))
        guard()
        plane = add(factory.AddNewPlane3Points(*refs), label + "_plane")
        guard()
        shape = factory.AddNewHybridSplit(ref(source), ref(plane), policy.orientation)
    elif op == "cad.extend_strip":
        parent = created(doc, args["parent"])
        identity = policy.terminal(rule, before["parent"])
        boundary, = (r for _, r in _search(doc, parent, "Edge") if _key(r.DisplayName) == identity)
        guard()
        shape = factory.AddNewExtrapolLength(boundary, ref(parent), float(rule["cut_mm"]))
        shape.SetAssemble(True)
    elif op == "cad.join_strip":
        parent = created(doc, args["parent"])
        rim = feature(workspace.source, doc, rule["rim"])
        guard()
        shape = factory.AddNewJoin(ref(parent), ref(rim))
        shape.SetConnex(True)
        shape.SetSimplify(False)
    else:
        raise ValueError("Unexpected strip operation")
    add(shape, label)
    part.Update()
    return {"rule": rule, "protected": before, "surface": sample(doc, shape)}


def inspect(doc, command, initial, *, workspace, policy):
    current = snapshot(workspace, doc, command["args"])
    actual = sample(doc, created(doc, fingerprint(command)))
    audit = compare_protected(initial["protected"], current)
    same = compare_protected({"result": initial["surface"]}, {"result": actual})["result"]["passed"]
    unchanged = all(r["passed"] for r in audit.values())
    rule = initial["rule"]
    checks = policy.evaluate(rule, actual, command["tool"])
    return dict(checks, rule=rule, surface=actual, protected_regions=audit, protected_unchanged=unchanged,
                reopened_consistent=same, passed=checks["passed"] and unchanged and same)


def apply(workspace, policy, command):
    return workspace.apply(command, build=partial(build, workspace=workspace, policy=policy),
                           inspect=partial(inspect, workspace=workspace, policy=policy))
