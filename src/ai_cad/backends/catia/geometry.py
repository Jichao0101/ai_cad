"""V5 read operations. COM objects and transient selections do not leave this module."""
from hashlib import sha256
from math import dist, isclose, isfinite

from .inventory import objects


def _vector(measurable, method, count, *args, used=None):
    import pythoncom
    from win32com.client import VARIANT

    out = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [None] * count)
    dispatch = measurable._oleobj_
    dispatch.Invoke(dispatch.GetIDsOfNames(method), 0, 1, 0, *args, out)
    return _numbers(out.value[:used])


def _numbers(seq):
    result = [float(n) for n in seq]
    if not all(isfinite(n) for n in result):
        raise ValueError("Invalid geometry measurement")
    return result


def _search(doc, feature, kind):
    selection = doc.Selection
    if selection.Count2:
        raise RuntimeError("Unexpected active selection")
    try:
        selection.Add(feature)
        selection.Search(f"Topology.CGM{kind},sel")
        return [(selection.Item2(i).Value, selection.Item2(i).Reference)
                for i in range(1, selection.Count2 + 1)]
    finally:
        selection.Clear()


def _key(text):
    if not text:
        raise ValueError("Missing topology identity")
    return sha256(text.encode("utf-8")).hexdigest()


def _fields(text, prefix):
    """Read only immediate children in known V5 selection encodings."""
    if not text.startswith(prefix + ":(") or not text.endswith(")"):
        return []
    body = text[len(prefix) + 2:-1]
    depth = start = 0
    items = []
    for i, ch in enumerate(body):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return []
        elif ch == ";" and depth == 0:
            items.append(body[start:i])
            start = i + 1
    return items + [body[start:]] if depth == 0 else []


def incidence(text, faces):
    """Exact matches only. A border label alone does not identify its supporting face."""
    border = _fields(text, "Selection_BorderREdge")
    if border and _fields(border[0], "BEdge"):
        return "free", list(faces.values()) if len(faces) == 1 else []
    pair = _fields(text, "Selection_REdge")
    if pair:
        refs = [f for f in _fields(pair[0], "Edge") if _fields(f, "Face")]
        if len(set(refs)) == len(refs) == 2 and all(f in faces for f in refs):
            return "shared", [faces[f] for f in refs]
    return "unknown", []


def topology(doc, feature):
    spa = doc.GetWorkbench("SPAWorkbench")
    faces, edges, face_keys = [], [], {}
    for _, reference in _search(doc, feature, "Face"):
        measured = spa.GetMeasurable(reference)
        text = reference.DisplayName
        identity = _key(text)
        parts = _fields(text, "Selection_RSur")
        if parts and _fields(parts[0], "Face"):
            if parts[0] in face_keys:
                raise ValueError("Ambiguous face identity")
            face_keys[parts[0]] = identity
        area, = _numbers([measured.Area])
        faces.append({"id": identity, "area_mm2": area * 1e6,
                      "center_mm": _vector(measured, "GetCOG", 3)})
    if len(faces) != len(face_keys):
        face_keys.clear()
    for _, ref in _search(doc, feature, "Edge"):
        edge = spa.GetMeasurable(ref)
        points = _vector(edge, "GetPointsOnCurve", 9)
        text = ref.DisplayName
        kind, owners = incidence(text, face_keys)
        length, = _numbers([edge.Length])
        edges.append({"id": _key(text), "length_mm": length, "kind": kind, "faces": owners,
                      "start_mm": points[:3], "middle_mm": points[3:6], "end_mm": points[6:]})
    if not faces or not edges or any(len({v["id"] for v in rows}) != len(rows) for rows in (faces, edges)):
        raise ValueError("Incomplete or ambiguous topology")
    return {"faces": faces, "edges": edges, "frame": "part_absolute",
            "incidence_method": "v5_selection_labels", "continuity": "not_measured"}


def distance(doc, first, second):
    spa = doc.GetWorkbench("SPAWorkbench")
    a, b = [doc.Part.CreateReferenceFromObject(f) for f in (first, second)]
    measured = spa.GetMeasurable(a)
    value, = _numbers([measured.GetMinimumDistance(b)])
    points = _vector(measured, "GetMinimumDistancePoints", 9, b._oleobj_, used=6)
    start, end = points[:3], points[3:6]
    if value < 0 or not isclose(value, dist(start, end), rel_tol=1e-8, abs_tol=1e-6):
        raise ValueError("Closest points disagree with measured distance")
    return {"frame": "part_absolute", "minimum_mm": value, "first_mm": start, "second_mm": end,
            "delta_mm": [y - x for x, y in zip(start, end)]}


def matching_surfaces(doc, name, groups=()):
    """Search the allowed feature name recursively. Ordinals are valid only in this revision."""
    def walk(parent, path, indices):
        for i, group in enumerate(objects(parent.HybridBodies), 1):
            here = (*path, group.Name)
            if groups and here != groups[:len(here)]:
                continue
            if not groups or here == groups:
                for j, feature in enumerate(objects(group.HybridShapes), 1):
                    if feature.Name == name:
                        yield here, (*indices, i, j), feature
            if not groups or len(here) < len(groups):
                yield from walk(group, here, (*indices, i))

    yield from walk(doc.Part, (), ())


def signature(doc, feature):
    """Use surface properties, independent of the display name or selection order."""
    spa = doc.GetWorkbench("SPAWorkbench")
    measure = spa.GetMeasurable(doc.Part.CreateReferenceFromObject(feature))
    area, = _numbers([measure.Area])
    if area <= 0:
        raise ValueError("Expected a surface")
    return {"area_mm2": area * 1e6, "center_mm": _vector(measure, "GetCOG", 3)}


def bound_surface(doc, role):
    (_, _, feature), = matching_surfaces(doc, role.feature, role.groups)
    data = signature(doc, feature)
    if role.differences(data):
        raise ValueError("Surface binding changed")
    return feature, data


def vertices(doc, feature):
    spa = doc.GetWorkbench("SPAWorkbench")
    return [(_vector(spa.GetMeasurable(r), "GetPoint", 3), r)
            for _, r in _search(doc, feature, "Vertex")]


def point_positions(doc, shape):
    from ai_cad.operators.geometry.symmetry import MM
    points = []
    for p, _ in vertices(doc, shape):
        if all(dist(p, q) > MM for q in points):
            points.append(p)
    return points

def sample_borders(doc, feature, limit):
    """Evenly spaced label sample only. Unresolved incidence cannot authorize construction."""
    if type(limit) is not int or limit < 2:
        raise ValueError("Expected a finite sampling budget")
    sel = doc.Selection
    if sel.Count2:
        raise RuntimeError("Selection occupied")
    spa = doc.GetWorkbench("SPAWorkbench")
    edges = []
    try:
        sel.Add(feature)
        sel.Search("Topology.CGMEdge,sel")
        total = sel.Count2
        indices = (range(1, total+1) if total <= limit else
                   [1 + i*(total-1)//(limit-1) for i in range(limit)])
        for i in indices:
            ref = sel.Item2(i).Reference
            text = ref.DisplayName
            if incidence(text, {})[0] != "free":
                continue
            edge = spa.GetMeasurable(ref)
            points = _vector(edge, "GetPointsOnCurve", 9)
            edges.append(dict(id=_key(text), length_mm=_numbers([edge.Length])[0],
                              kind="free", faces=[], start_mm=points[:3], middle_mm=points[3:6],
                              end_mm=points[6:]))
        return dict(inspected=len(indices), edges=edges, faces=[], complete=False)
    finally:
        sel.Clear()
