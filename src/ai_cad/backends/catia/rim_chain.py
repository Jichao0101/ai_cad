"""Bind a continuous half rim to current A-surface edges and the verified local axis."""
from math import dist

from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.rim_chain import ON_PLANE, choose, eligible, orientation
from ai_cad.operators.geometry.symmetry import DIRECTION, MM
from .geometry import _fields, _key, _search, _vector
from .local_frame import AXIS
from .projected_gap import supports

GROUP = "RimGuide"
RAW = "HalfRimExtract"
ORDERED = "HalfRimOriented"


def editable(label):
    for name in ("REdge", "BorderREdge", "WireREdge"):
        fields = _fields(label, "Selection_"+name)
        if fields and fields[0].startswith(("Edge:(", "BEdge:(", "Wire:(", "WireEdge:(")):
            return (name+":("+fields[0]+";WithPermanentBody;WithoutBuildError;"
                    "WithSelectingFeatureSupport;MFBRepVersion_CXR15)")
    raise ValueError("Unsupported edge encoding")


def context(doc, workspace, command, role):
    frame = workspace.lookup(command["args"]["parent"])[1]["readback"]
    group, _, skin, signature = supports(doc, role)
    axis = doc.Part.AxisSystems.Item(AXIS)
    if (not doc.Part.IsUpToDate(axis) or not same_surface(frame["gap"]["surface"], signature)
            or dist(_vector(axis, "GetOrigin", 3), frame["origin_mm"]) > MM
            or any(dist(_vector(axis, "Get"+k.upper()+"Axis", 3), frame[k]) > DIRECTION for k in "xyz")):
        raise ValueError("Changed frame or A surface")
    seed = group.HybridShapes.Item("ClosestSurfacePoint")
    measurable = doc.GetWorkbench("SPAWorkbench").GetMeasurable(doc.Part.CreateReferenceFromObject(seed))
    if dist(_vector(measurable, "GetPoint", 3), frame["seed_mm"]) > MM:
        raise ValueError("Changed nine-o'clock seed")
    return frame, skin, measurable


def select(doc, skin, frame, seed):
    spa = doc.GetWorkbench("SPAWorkbench")
    edges, refs = [], {}
    for _, ref in _search(doc, skin, "Edge"):
        measured = spa.GetMeasurable(ref)
        key = _key(ref.DisplayName)
        refs[key] = ref
        edges.append(dict(id=key, samples_mm=_vector(measured, "GetPointsOnCurve", 9),
                          length_mm=float(measured.Length)))
    records = eligible(frame, edges)
    distances = {r["id"]: float(seed.GetMinimumDistance(refs[r["id"]])) for r in records if r["near"]}
    anchored = {key for key, gap in distances.items() if 0 <= gap <= ON_PLANE}
    chain = choose(records, anchored)
    selected = [doc.Part.CreateReferenceFromBRepName(editable(refs[key].DisplayName), skin)
                for key in chain["edge_ids"]]
    chain.update(scanned=len(edges), eligible_count=len(records),
                 seed_edges=[key for key in chain["edge_ids"] if key in anchored])
    return chain, selected


def measure(doc, chain, inverse, seed):
    part = doc.Part
    spa = doc.GetWorkbench("SPAWorkbench")
    group = part.HybridBodies.Item(GROUP)
    raw = group.HybridShapes.Item(RAW)
    curve = group.HybridShapes.Item(ORDERED) if inverse else raw
    ref = part.CreateReferenceFromObject(curve)
    m = spa.GetMeasurable(ref)
    samples = _vector(m, "GetPointsOnCurve", 9)
    gap = float(seed.GetMinimumDistance(ref))
    count, length = int(raw.GetNbConstraints()), float(m.Length)
    ok = (orientation(samples, chain) == 1 and part.IsUpToDate(curve) and part.IsUpToDate(raw)
          and count == len(chain["edge_ids"]) and abs(length-chain["length_mm"]) <= ON_PLANE
          and 0 <= gap <= ON_PLANE)
    return dict(chain=chain, inverse=inverse, curve_mm=length, samples_mm=samples,
                constraint_count=count, seed_gap_mm=gap, passed=bool(ok))


def build(doc, command, guard, *, workspace, role):
    frame, skin, seed = context(doc, workspace, command, role)
    part = doc.Part
    if any(part.HybridBodies.Item(i).Name == GROUP for i in range(1, part.HybridBodies.Count+1)):
        raise ValueError("Existing rim guide")
    chain, refs = select(doc, skin, frame, seed)
    guard()
    factory = part.HybridShapeFactory
    group = part.HybridBodies.Add()
    group.Name = GROUP
    part.InWorkObject = group
    guard()
    raw = factory.AddNewExtractMulti(refs[0])
    raw.Name = RAW
    group.AppendHybridShape(raw)
    # Explicit non-propagating references. V5 requires threshold arguments even when disabled.
    for i, ref in enumerate(refs, 1):
        guard()
        raw.AddConstraintTolerant(ref, 3, False, False, .1, .5, .98, i)
        for kind in ("Distance", "Angular", "Curvature"):
            getattr(raw, "Set"+kind+"ThresholdActivity")(i, False)
    part.UpdateObject(raw)
    ref = part.CreateReferenceFromObject(raw)
    m = doc.GetWorkbench("SPAWorkbench").GetMeasurable(ref)
    inverse = orientation(_vector(m, "GetPointsOnCurve", 9), chain) < 0
    if inverse:
        guard()
        curve = factory.AddNewInverse(ref, -1)
        curve.Name = ORDERED
        group.AppendHybridShape(curve)
        part.UpdateObject(curve)
    guard()
    part.Update()
    return measure(doc, chain, inverse, seed)


def inspect(doc, command, initial, *, workspace, role):
    frame, _, seed = context(doc, workspace, command, role)
    actual = measure(doc, initial["chain"], initial["inverse"], seed)
    actual["passed"] = (initial["passed"] and actual["passed"]
                        and abs(initial["curve_mm"]-actual["curve_mm"]) <= ON_PLANE
                        and dist(initial["samples_mm"], actual["samples_mm"]) <= ON_PLANE)
    actual["frame"] = {k: frame[k] for k in ("origin_mm", "x", "y", "z", "seed_mm")}
    return actual
