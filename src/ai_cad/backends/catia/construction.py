"""Scoped surface primitives. Role and parent references resolve inside this document only."""
from .operations import effect
from ai_cad.operators.cad.surface_constraints import check_blend, check_loft, distinct, ratio as check_ratio
from ai_cad.operators.geometry.roles import resolve
from .geometry import _key, _search, matching_surfaces, signature, topology, _vector, _numbers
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


class SurfaceOperations:
    def __init__(self, doc, workspace, guard, key, parent):
        self._doc = doc
        self._workspace = workspace
        self._guard = guard
        self._key = key
        self._parent = parent
        self._part = doc.Part
        self._ref = self._part.CreateReferenceFromObject
        self._factory = self._part.HybridShapeFactory
        self._group = None
        self.writes = []
        self._local = {}

    def _object(self, role):
        if role is None:
            if not self._parent:
                raise ValueError("Missing upstream feature")
            return created(self._doc, self._parent)
        return feature(self._workspace.source, self._doc, role)

    def _add(self, shape, suffix=""):
        self._guard()
        if self._group is None:
            self._group = self._part.HybridBodies.Add()
            self._group.Name = name(self._key)
        self._group.AppendHybridShape(shape)
        shape.Name = name(self._key)+suffix
        self._part.UpdateObject(shape)
        if not suffix:
            self._part.Update()

    def _select(self, role, kind, identity):
        ref, = [r for _, r in _search(self._doc, self._object(role), kind) if _key(r.DisplayName) == identity]
        return ref

    def protected(self):
        return protections(self._workspace, self._doc)

    def sample(self, role):
        obj = self._object(role)
        return {**signature(self._doc, obj), **topology(self._doc, obj)}

    def exchange_result(self, pieces):
        """Export only a closed-and-reopened read-only trial, never the live input."""
        from uuid import uuid4
        path = self._workspace.root / (uuid4().hex+".stp")
        if not self._doc.ReadOnly or path.exists():
            raise ValueError("Unexpected measurement context")
        rows = []
        if pieces>1:
            for index in range(pieces):
                label = name(self._key)
                row, = matching_surfaces(self._doc,label+"_sheet"+str(index),(label,))
                rows.append(topology(self._doc,row[2]))
        else:
            rows.append(self.result())
        self._doc.ExportData(str(path),"stp")
        return path,rows

    def result(self):
        obj = created(self._doc, self._key)
        return {**signature(self._doc, obj), **topology(self._doc, obj)}

    def boundary_constraints(self):
        obj = created(self._doc, self._key)
        if describe(obj)["type"] != "HybridShapeFill" or obj.Continuity != 1:
            return []
        return [dict(continuity=obj.GetBoundaryContinuity(i),
                     support=bool(obj.GetSupportAtPosition(i).DisplayName))
                for i in range(1, obj.GetBoundSize()+1)]

    def measure(self):
        return measure(self._doc, created(self._doc, self._key))

    def area(self, role):
        return signature(self._doc, self._object(role))["area_mm2"]

    def extension_settings(self):
        shape = created(self._doc, self._key)
        return {"length_mm": float(shape.Length.Value), "assembled": bool(shape.IsAssemble())}

    def orientation(self):
        return int(created(self._doc, self._key).Orientation)

    @effect
    def extrapolate(self, role, edge, length):
        boundary = self._select(role, "Edge", edge)
        self._guard()
        shape = self._factory.AddNewExtrapolLength(boundary, self._ref(self._object(role)), float(length))
        shape.SetAssemble(True)
        self._add(shape)

    @effect
    def split(self, role, plane, orientation):
        self._guard()
        if isinstance(plane, str):
            cutter = getattr(self._part.OriginElements, plane)
        else:
            refs = []
            for i, coords in enumerate(plane):
                self._guard()
                point = self._factory.AddNewPointCoord(*coords)
                self._add(point, "_p"+str(i))
                refs.append(self._ref(point))
            self._guard()
            cutter = self._factory.AddNewPlane3Points(*refs)
            self._add(cutter, "_plane")
        self._guard()
        self._add(self._factory.AddNewHybridSplit(self._ref(self._object(role)), self._ref(cutter), orientation))

    @effect
    def extrude_edge(self, role, edge, direction, length):
        boundary = self._select(role, "Edge", edge)
        self._guard()
        axis = self._factory.AddNewDirectionByCoord(*direction)
        self._add(self._factory.AddNewExtrude(boundary, float(length), 0., axis))

    @effect
    def fill(self, roles, edges):
        refs = {}
        for role in roles:
            for _, r in _search(self._doc, self._object(role), "Edge"):
                ident = _key(r.DisplayName)
                if ident in edges and ident in refs:
                    raise ValueError("Ambiguous boundary reference")
                refs[ident] = r
        bounds = [refs[key] for key in edges]
        self._guard()
        shape = self._factory.AddNewFill()
        for bound in bounds:
            shape.AddBound(bound)
        shape.Continuity = 0
        self._add(shape)

    @effect
    def supported_fill(self, boundaries):
        pairs = [(self._select(role, "Edge", edge), self._ref(self._object(role)))
                 for role, edge in boundaries]
        self._guard()
        shape = self._factory.AddNewFill()
        for bound, _ in pairs:
            shape.AddBound(bound)
        shape.Continuity = 1
        for i, (_, support) in enumerate(pairs, 1):
            shape.AddSupportAtBound(shape.GetBoundAtPosition(i), support)
            shape.SetBoundaryContinuity(1, i)
        self._add(shape)

    def _pair(self, first, second):
        a, b = [self._select(role, "Edge", edge) for role, edge in (first, second)]
        self._guard()
        def section(ref, suffix):
            curve = self._factory.AddNewExtract(ref)
            curve.PropagationType = 3
            curve.ComplementaryExtract = False
            curve.IsFederated = False
            self._add(curve, suffix)
            return self._ref(curve)

        a = section(a, "_section1")
        b = section(b, "_section2")
        # Extraction may reverse an edge relative to its original BRep.
        spa = self._doc.GetWorkbench("SPAWorkbench")
        p, q = [_vector(spa.GetMeasurable(ref), "GetPointsOnCurve", 9) for ref in (a, b)]
        dot = sum((p[i+6]-p[i])*(q[i+6]-q[i]) for i in range(3))
        if abs(dot) < 1e-10:
            raise ValueError("Unresolved section alignment")
        return a,b,1 if dot>0 else -1

    @effect
    def extract_local(self, role, edge, label):
        ref = self._select(role,"Edge",edge)
        self._guard()
        curve = self._factory.AddNewExtract(ref)
        curve.PropagationType = 3
        curve.ComplementaryExtract = False
        curve.IsFederated = False
        self._named(curve,label)
        spa = self._doc.GetWorkbench("SPAWorkbench")
        points = _vector(spa.GetMeasurable(self._local[label]),"GetPointsOnCurve",9)
        chord = [points[i+6]-points[i] for i in range(3)]
        if not hasattr(self,"_chord"):
            self._chord = chord
        dot = sum(a*b for a,b in zip(chord,self._chord))
        if abs(dot)<1e-10:
            raise ValueError("Unresolved curve orientation")
        return 1 if dot>0 else -1

    @effect
    def rails(self, first, second):
        left,right,self._alignment = self._pair(first,second)
        self._local = {"left":left,"right":right}
        return self._alignment

    def _named(self, feature, label):
        if not label or label in self._local:
            raise ValueError("Duplicate or empty construction label")
        self._add(feature,"_"+label)
        self._local[label] = self._ref(feature)

    @effect
    def point_at(self, curve, fraction, reverse, label):
        check_ratio(fraction)
        if type(reverse) is not bool:
            raise ValueError("Expected boolean reversal")
        self._guard()
        self._named(self._factory.AddNewPointOnCurveFromPercent(
            self._local[curve],float(fraction),reverse),label)

    @effect
    def between(self, first, second, ratio, label):
        check_ratio(ratio,interior=True)
        distinct([first,second],2)
        self._guard()
        self._named(self._factory.AddNewPointBetween(
            self._local[first],self._local[second],float(ratio),1),label)

    @effect
    def spline(self, points, label):
        distinct(points,2)
        self._guard()
        curve = self._factory.AddNewSpline()
        for point in points:
            curve.AddPoint(self._local[point])
        curve.SetClosing(0)
        self._named(curve,label)

    @effect
    def loft(self, sections, guides, label=""):
        check_loft(sections,guides)
        self._guard()
        shape = self._factory.AddNewLoft()
        for section,orientation in sections:
            shape.AddSectionToLoft(self._local[section],orientation,None)
        for guide in guides:
            shape.AddGuide(self._local[guide])
        if label:
            self._named(shape,label)
        else:
            self._add(shape)

    @effect
    def stitch(self, labels):
        distinct(labels,2)
        self._guard()
        shape = self._factory.AddNewJoin(*[self._local[k] for k in labels[:2]])
        for k in labels[2:]:
            shape.AddElement(self._local[k])
        shape.SetConnex(True)
        shape.SetSimplify(False)
        self._add(shape)

    @effect
    def detached_edge(self, role, identity, label):
        edge = self._select(role,"Edge",identity)
        self._guard()
        if not hasattr(self,"_local"):
            self._local = {}
        source = self._factory.AddNewExtract(edge)
        source.PropagationType = 3
        self._add(source,"_"+label+"_extract")
        self._part.InWorkObject = source
        self._guard()
        self._named(self._factory.AddNewCurveDatum(self._ref(source)),label)

    @effect
    def fill_curves(self, labels):
        distinct(labels,3)
        self._guard()
        shape = self._factory.AddNewFill()
        for label in labels:
            shape.AddBound(self._local[label])
        shape.Continuity = 0
        self._add(shape)

    @effect
    def section_distances(self, role, axis, offset, index):
        """Gauge only after building, on this private copy. No original interior enters fill."""
        self._guard()
        prefix = "_gauge"+str(index)
        origin = getattr(self._part.OriginElements, {"X":"PlaneYZ","Y":"PlaneZX","Z":"PlaneXY"}[axis])
        plane = self._factory.AddNewPlaneOffset(self._ref(origin),float(offset),False)
        self._add(plane,prefix)
        original,patch = self._object(role),created(self._doc,self._key)
        spa = self._doc.GetWorkbench("SPAWorkbench")
        measurements = []
        for j,(source,target) in enumerate(((original,patch),(patch,original))):
            self._guard()
            cut = self._factory.AddNewIntersection(self._ref(source),self._ref(plane))
            self._add(cut,prefix+"_"+str(j))
            self._guard()
            point = self._factory.AddNewPointOnCurveFromPercent(self._ref(cut),.5,False)
            self._add(point,prefix+"_mid"+str(j))
            m = spa.GetMeasurable(self._ref(point))
            gap, = _numbers([m.GetMinimumDistance(self._ref(target))])
            if gap<0:
                raise ValueError("Invalid point to face distance")
            measurements.append(gap)
        return measurements

    @effect
    def blend(self, first, second, continuity, tensions, transitions):
        check_blend(continuity,tensions,transitions)
        a,b,direction = self._pair(first,second)
        self._blend([a,b],[first[0],second[0]],direction,continuity,tensions,transitions)

    @effect
    def local_blend(self, labels, roles, direction, continuity, tensions, transitions):
        check_blend(continuity,tensions,transitions)
        distinct(labels,2)
        if len(labels)!=2 or len(roles)!=2 or type(direction) is not int or direction not in (-1,1):
            raise ValueError("Invalid local blend inputs")
        self._blend([self._local[k] for k in labels],roles,direction,continuity,tensions,transitions)

    def _blend(self, curves, roles, direction, continuity, tensions, transitions):
        self._guard()
        shape = self._factory.AddNewBlend()
        shape.Coupling = 1
        for i,(curve,source) in enumerate(zip(curves,roles,strict=True),1):
            shape.SetCurve(i,curve)
            shape.SetSupport(i,self._ref(self._object(source)))
            shape.SetOrientation(i,1 if i==1 else direction)
            shape.SetTransition(i,transitions[i-1])
            shape.SetContinuity(i,continuity[i-1])
            t = float(tensions[i-1])
            shape.SetTensionInDouble(i,2,t,t)
        self._add(shape)

    def blend_settings(self):
        obj = created(self._doc,self._key)
        return dict(continuity=[obj.GetContinuity(i) for i in (1,2)],
                    tensions=[obj.GetTensionInDouble(i,1).Value for i in (1,2)],
                    transitions=[obj.GetTransition(i) for i in (1,2)])

    @effect
    def bridge(self, first, second, orientation):
        if orientation not in (-1, 1):
            raise ValueError("Invalid section orientation")
        a,b,direction = self._pair(first,second)
        orientation *= direction
        closing = None
        shape = self._factory.AddNewLoft()
        shape.AddSectionToLoft(a, 1, closing)
        shape.AddSectionToLoft(b, orientation, closing)
        self._add(shape)

    @effect
    def extract(self, role, identity):
        face = self._select(role, "Face", identity)
        area = float(self._doc.GetWorkbench("SPAWorkbench").GetMeasurable(face).Area) * 1e6
        self._guard()
        shape = self._factory.AddNewExtract(face)
        shape.PropagationType = 3
        shape.ComplementaryExtract = False
        shape.IsFederated = False
        self._add(shape)
        return area

    @effect
    def join(self, roles, connected=True):
        first, *others = [self._ref(self._object(r)) for r in roles]
        self._guard()
        shape = self._factory.AddNewJoin(self._ref(self._object(None)), first)
        for other in others:
            self._guard()
            shape.AddElement(other)
        if connected:
            shape.SetConnex(True)
            shape.SetSimplify(False)
        self._add(shape)

    @effect
    def intersect(self, axis, offset):
        origin = getattr(self._part.OriginElements, {"X": "PlaneYZ", "Y": "PlaneZX", "Z": "PlaneXY"}[axis])
        self._guard()
        plane = self._factory.AddNewPlaneOffset(self._ref(origin), float(offset), False)
        self._add(plane, "_plane")
        self._guard()
        self._add(self._factory.AddNewIntersection(self._ref(self._object(None)), self._ref(plane)))

    def section(self):
        obj = created(self._doc, self._key)
        m = self._doc.GetWorkbench("SPAWorkbench").GetMeasurable(self._ref(obj))
        points = _vector(m, "GetPointsOnCurve", 9)
        return {"points_mm": [points[i:i+3] for i in (0, 3, 6)], "length_mm": _numbers([m.Length])[0]}
