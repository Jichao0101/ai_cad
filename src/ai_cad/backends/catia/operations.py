"""Document-local CATIA primitives. Only names, numeric data and edge indices leave this instance."""
from functools import wraps

from .geometry import point_positions, vertices, _fields, _key, _search, _vector, distance
from .inventory import describe, objects


def editable(label):
    for name in ("REdge", "BorderREdge", "WireREdge"):
        fields = _fields(label, "Selection_"+name)
        if fields and fields[0].startswith(("Edge:(", "BEdge:(", "Wire:(", "WireEdge:(")):
            return (name+":("+fields[0]+";WithPermanentBody;WithoutBuildError;"
                    "WithSelectingFeatureSupport;MFBRepVersion_CXR15)")
    raise ValueError("Unsupported edge encoding")


def effect(method):
    """Record a completed primitive within the candidate, prior to save verification."""
    @wraps(method)
    def call(self, *args, **kwargs):
        result = method(self, *args, **kwargs)
        self.writes.append(dict(operation=method.__name__, args=args, options=kwargs))
        return result
    return call


class CatiaOperations:
    def __init__(self, doc, guard, surface, signature):
        self._doc, self._guard = doc, guard
        self._part = doc.Part
        self._ref = self._part.CreateReferenceFromObject
        self._spa = doc.GetWorkbench("SPAWorkbench")
        self._factory = self._part.HybridShapeFactory
        self._surface = surface
        self.signature = signature
        self._edges = {}
        self.writes = []

    def _feature(self, key):
        if key is None:
            return self._surface
        group, name = key
        return self._part.HybridBodies.Item(group).HybridShapes.Item(name)

    def _measure(self, key):
        return self._spa.GetMeasurable(self._ref(self._feature(key)))

    def _add(self, key, feature, update=True):
        group, feature.Name = key
        self._part.HybridBodies.Item(group).AppendHybridShape(feature)
        if update:
            self._part.UpdateObject(feature)

    @effect
    def create_group(self, name, active=False):
        bodies = self._part.HybridBodies
        if any(b.Name == name for b in objects(bodies)):
            raise ValueError("Existing group: "+name)
        self._guard()
        group = bodies.Add()
        group.Name = name
        if active:
            self._part.InWorkObject = group

    @effect
    def update(self):
        self._guard()
        self._part.Update()

    def current(self, key):
        return bool(self._part.IsUpToDate(self._feature(key)))

    def frame(self, name):
        axis = self._part.AxisSystems.Item(name)
        if not self._part.IsUpToDate(axis):
            raise ValueError("Stale axis")
        return dict(origin_mm=_vector(axis, "GetOrigin", 3),
                    **{k: _vector(axis, "Get"+k.upper()+"Axis", 3) for k in "xyz"})

    def plane(self, key):
        return _vector(self._measure(key), "GetPlane", 9)

    def point(self, key):
        return _vector(self._measure(key), "GetPoint", 3)

    def unique_point(self, key):
        point, = point_positions(self._doc, self._feature(key))
        return point

    def curve(self, key):
        m = self._measure(key)
        return float(m.Length), _vector(m, "GetPointsOnCurve", 9)

    def gap(self, first, second):
        return float(self._measure(first).GetMinimumDistance(self._ref(self._feature(second))))

    def closest(self, first, second):
        return distance(self._doc, self._feature(first), self._feature(second))

    def _refs(self, key):
        if key not in self._edges:
            self._edges[key] = [r for _, r in _search(self._doc, self._feature(key), "Edge")]
        return self._edges[key]

    def edge_lengths(self, key):
        return [float(self._spa.GetMeasurable(r).Length) for r in self._refs(key)]

    def edges(self, key, identities=False):
        rows = []
        for i, ref in enumerate(self._refs(key)):
            m = self._spa.GetMeasurable(ref)
            rows.append(dict(id=_key(ref.DisplayName) if identities else i, length_mm=float(m.Length),
                             samples_mm=_vector(m, "GetPointsOnCurve", 9)))
        return rows

    def edge_gap(self, key, index, other):
        return float(self._measure(other).GetMinimumDistance(self._refs(key)[index]))

    def circle(self, key, index):
        from pywintypes import com_error
        m = self._spa.GetMeasurable(self._refs(key)[index])
        try:
            radius = float(m.Radius)
        except (com_error, AttributeError):
            return None
        return _vector(m, "GetCenter", 3), radius

    def _editable(self, key, index):
        label = self._refs(key)[index].DisplayName
        return self._part.CreateReferenceFromBRepName(editable(label), self._feature(key))

    @effect
    def extract_many(self, dest, key, indices):
        refs = [self._editable(key, i) for i in indices]
        self._guard()
        raw = self._factory.AddNewExtractMulti(refs[0])
        self._add(dest, raw, False)
        for i, ref in enumerate(refs, 1):
            self._guard()
            raw.AddConstraintTolerant(ref, 3, False, False, .1, .5, .98, i)
            for kind in ("Distance", "Angular", "Curvature"):
                getattr(raw, "Set"+kind+"ThresholdActivity")(i, False)
        self._part.UpdateObject(raw)

    def constraint_count(self, key):
        return int(self._feature(key).GetNbConstraints())

    @effect
    def inverse(self, dest, key):
        self._guard()
        self._add(dest, self._factory.AddNewInverse(self._ref(self._feature(key)), -1))

    @effect
    def extract(self, dest, key, index):
        self._guard()
        feature = self._factory.AddNewExtract(self._editable(key, index))
        feature.PropagationType = 3
        feature.ComplementaryExtract = False
        feature.IsFederated = False
        self._add(dest, feature)

    def extraction(self, key):
        obj = self._feature(key)
        return obj.Elem.DisplayName, obj.PropagationType == 3

    @effect
    def extrapolate(self, dest, key, start, tolerance, length):
        from math import dist
        curve = self._feature(key)
        boundary, = [r for p, r in vertices(self._doc, curve) if dist(p, start) <= tolerance]
        self._guard()
        obj = self._factory.AddNewExtrapolLength(boundary, self._ref(curve), length)
        obj.ContinuityType = 1
        obj.SetAssemble(True)
        self._add(dest, obj)

    @effect
    def set_extension(self, key, length):
        obj = self._feature(key)
        self._guard()
        obj.GetLength(1).Value = length
        self._part.UpdateObject(obj)

    def extension(self, key):
        return float(self._feature(key).GetLength(1).Value)

    @effect
    def point_on_curve(self, dest, key, ratio, reverse, update=True):
        self._guard()
        obj = self._factory.AddNewPointOnCurveFromPercent(self._ref(self._feature(key)), ratio, reverse)
        self._add(dest, obj, update)

    @effect
    def set_ratio(self, key, ratio):
        obj = self._feature(key)
        self._guard()
        obj.Ratio.Value = ratio
        self._part.UpdateObject(obj)

    def ratio(self, key):
        return float(self._feature(key).Ratio.Value)

    @effect
    def split(self, dest, key, cuts):
        first, side = cuts[0]
        self._guard()
        obj = self._factory.AddNewHybridSplit(self._ref(self._feature(key)), self._ref(self._feature(first)), side)
        for point, side in cuts[1:]:
            obj.AddCuttingElem(self._ref(self._feature(point)), side)
        self._add(dest, obj)

    @effect
    def intersect(self, dest, first, second):
        self._guard()
        self._add(dest, self._factory.AddNewIntersection(self._ref(self._feature(first)), self._ref(self._feature(second))))

    @effect
    def extremum(self, dest, key, vector, maximum):
        self._guard()
        direction = self._factory.AddNewDirectionByCoord(*vector)
        self._add(dest, self._factory.AddNewExtremum(self._ref(self._feature(key)), direction, int(maximum)))

    @effect
    def local_point(self, dest, axis, xyz):
        self._guard()
        obj = self._factory.AddNewPointCoord(*xyz)
        obj.RefAxisSystem = self._ref(self._part.AxisSystems.Item(axis))
        self._add(dest, obj)

    def uses_axis(self, key, axis):
        return self._feature(key).RefAxisSystem.DisplayName == self._ref(self._part.AxisSystems.Item(axis)).DisplayName

    @effect
    def offset(self, dest, key, plane, amount, reverse):
        self._guard()
        obj = self._factory.AddNewCurvePar(self._ref(self._feature(key)), self._ref(self._feature(plane)),
                                           amount, reverse, False)
        self._add(dest, obj)

    @effect
    def reverse_offset(self, key, reverse):
        obj = self._feature(key)
        self._guard()
        obj.InvertDirection = reverse
        self._part.UpdateObject(obj)

    def offset_state(self, key, source, plane):
        obj = self._feature(key)
        linked = (obj.CurveOffseted.DisplayName == self._ref(self._feature(source)).DisplayName
                  and obj.Support.DisplayName == self._ref(self._feature(plane)).DisplayName)
        return float(obj.Offset.Value), bool(obj.InvertDirection), linked

    def has_parameter_prefix(self, prefix):
        return any(p.Name.split("\\")[-1].startswith(prefix) for p in objects(self._part.Parameters))

    @effect
    def dimension(self, name, mm):
        self._guard()
        param = self._part.Parameters.CreateDimension(name, "LENGTH", 0.)
        param.ValuateFromString(f"{mm}mm")
        return self._part.Parameters.GetNameToUseInRelation(param)

    def length_value(self, name):
        return float(self._part.Parameters.Item(name).Value)

    @effect
    def link_offset(self, key, name, expression):
        self._guard()
        self._part.Relations.CreateFormula(name, "", self._feature(key).Offset, expression)

    def formula(self, key):
        relation = self._feature(key).Offset.OptionalRelation
        return relation.Name, [relation.GetInParameter(i).Name.split("\\")[-1]
                               for i in range(1, relation.NbInParameters+1)]

    @effect
    def project_curves(self, dest, plane, frame, projections):
        group, name = dest
        sketches = self._part.HybridBodies.Item(group).HybridSketches
        if any(s.Name == name for s in objects(sketches)):
            raise ValueError("Existing sketch")
        self._guard()
        sketch = sketches.Add(self._ref(self._feature(plane)))
        sketch.Name = name
        sketch.SetAbsoluteAxisData(tuple(frame))
        factory = sketch.OpenEdition()
        try:
            for key, report_id in projections:
                self._guard()
                obj = factory.CreateProjection(self._ref(self._feature(key)))
                obj.Construction = True
                obj.ReportName = report_id
        finally:
            sketch.CloseEdition()

    def _sketch(self, key):
        group, name = key
        return self._part.HybridBodies.Item(group).HybridSketches.Item(name)

    def sketch_frame(self, key):
        sketch = self._sketch(key)
        if not self._part.IsUpToDate(sketch):
            raise ValueError("Stale sketch")
        return _vector(sketch, "GetAbsoluteAxisData", 9)

    def projection(self, key, report_id, point):
        element, = [e for e in objects(self._sketch(key).GeometricElements)
                    if describe(e)["type"] == "Geometry2D" and e.ReportName == report_id]
        ref = self._ref(element)
        m = self._spa.GetMeasurable(ref)
        return (float(m.Length), _vector(m, "GetPointsOnCurve", 9),
                float(self._measure(point).GetMinimumDistance(ref)), bool(element.Construction))
