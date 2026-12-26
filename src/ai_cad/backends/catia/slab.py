"""Solid features and measurements on one isolated document."""
from .construction import SurfaceOperations, name
from .geometry import _numbers, _search, _vector
from .inventory import objects
from .operations import effect


class SolidOperations(SurfaceOperations):
    def body(self):
        if self._part.Bodies.Count != 1:
            raise ValueError("Expected an isolated single-body document")
        return self._part.MainBody

    def matches(self, features, *, parent=False):
        return bool(features and features[-1] == name(self._parent if parent else self._key))

    @effect
    def thicken(self, role, thickness):
        body = self.body()
        if body.Shapes.Count:
            raise ValueError("Thickening requires an empty solid body")
        sheet = self._object(role)
        self._guard()
        self._part.InWorkObject = body
        shape = self._part.ShapeFactory.AddNewThickSurface(self._ref(sheet), 0, thickness, 0.)
        self._guard()
        shape.Name = name(self._key)
        self._part.Update()

    @effect
    def mirror(self, normal, offset):
        part = self._part
        body = self.body()
        label = name(self._key)
        self._guard()
        group = part.HybridBodies.Add()
        group.Name = label + "_datum"
        plane = self._factory.AddNewPlaneEquation(*normal, float(offset))
        group.AppendHybridShape(plane)
        plane.Name = label + "_plane"
        part.UpdateObject(plane)
        self._guard()
        part.InWorkObject = body
        shape = part.ShapeFactory.AddNewMirror(self._ref(plane))
        self._guard()
        shape.Name = label
        part.Update()

    def solid(self):
        doc, body = self._doc, self.body()
        spa = self._spa
        m = spa.GetMeasurable(self._ref(body))
        volume, area = _numbers([m.Volume, m.Area])
        points = []
        for _, ref in _search(doc, body, "Edge"):
            values = _vector(spa.GetMeasurable(ref), "GetPointsOnCurve", 9)
            points.extend([values[:3], values[6:]])
        self._faces = [ref for _, ref in _search(doc, body, "Face")]
        thick = body.Shapes.Item(1)
        return dict(volume_mm3=volume*1e9, area_mm2=area*1e6, center_mm=_vector(m, "GetCOG", 3),
                    vertices_mm=points, centers=[_vector(spa.GetMeasurable(r), "GetCOG", 3) for r in self._faces],
                    top_mm=float(thick.TopOffset.Value), bottom_mm=float(thick.BotOffset.Value),
                    features=[s.Name for s in objects(body.Shapes)])

    def nearest_faces(self, first, second):
        spa = self._spa
        gap, (a, b) = min(((float(spa.GetMeasurable(self._faces[i]).GetMinimumDistance(self._faces[j])), (i, j))
                           for i in first for j in second), key=lambda item: item[0])
        nearest = _vector(spa.GetMeasurable(self._faces[a]), "GetMinimumDistancePoints", 9,
                          self._faces[b]._oleobj_, used=6)
        return gap, nearest
