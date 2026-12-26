"""Version-bound read session. Never hold COM references while a model is deciding."""
from math import dist, isclose
from .geometry import signature, distance, _key, _vector, _numbers, incidence
from .inventory import open_readonly
from .reader import _serial
from .session import connect


class LazyGeometry:
    def __init__(self, source, groups):
        self.source = source
        self.groups = tuple(groups)
        self.names = {}
        self.samples = {}
        self.calls = []
        self._clouds = {}

    def _read(self, operation):
        src = self.source
        with _serial:
            src.verify()
            with open_readonly(connect(src.pid, src.exe), src.copy) as doc:
                group = doc.Part
                for name in self.groups:
                    bodies = group.HybridBodies
                    group, = [o for o in (bodies.Item(i) for i in range(1, bodies.Count+1)) if o.Name == name]
                result = operation(doc, group.HybridShapes)
            src.verify()
        return result

    def catalog(self):
        def read(doc, shapes):
            records = {}
            allowed = {r.feature: r for r in self.source.roles if r.groups == self.groups}
            if not allowed or len(allowed) != len(self.source.roles):
                raise ValueError('Missing or ambiguous scope')
            for i in range(1, shapes.Count+1):
                obj = shapes.Item(i)
                name = obj.Name
                if name in allowed:
                    value = signature(doc, obj)
                    if allowed[name].differences(value):
                        raise ValueError("Signature changed")
                    records[f"S{i}"] = (name, value)
            if len(records) != len(allowed) or {v[0] for v in records.values()} != set(allowed):
                raise ValueError("Missing or duplicated feature")
            return records
        records = self._read(read)
        self.names = {k: name for k, (name, _) in records.items()}
        self.calls.append(dict(operation="catalog", signatures=len(records)))
        return {k: value for k, (_, value) in records.items()}

    def _object(self, shapes, key):
        if key not in self.names:
            raise ValueError("Unknown support")
        obj = shapes.Item(int(key[1:]))
        if obj.Name != self.names[key]:
            raise ValueError("Changed support")
        return obj

    def page(self, key, offset=0, limit=8):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("Invalid page")
        def read(doc, shapes):
            obj = self._object(shapes, key)
            sel = doc.Selection
            if sel.Count2:
                raise RuntimeError("Selection occupied")
            try:
                sel.Add(obj)
                sel.Search("Topology.CGMEdge,sel")
                total = sel.Count2
                if offset >= total:
                    raise ValueError("Unknown edge page")
                stop = min(total, offset+limit)
                spa = doc.GetWorkbench("SPAWorkbench")
                edges = {}
                for i in range(offset+1, stop+1):
                    ref = sel.Item2(i).Reference
                    label = ref.DisplayName
                    m = spa.GetMeasurable(ref)
                    p = _vector(m, "GetPointsOnCurve", 9)
                    edges[f"{key}E{i}"] = dict(identity=_key(label), kind=incidence(label, {})[0],
                        length_mm=_numbers([m.Length])[0], start_mm=p[:3], middle_mm=p[3:6], end_mm=p[6:])
                return dict(edges=edges, total=total, next_offset=stop if stop < total else None)
            finally:
                sel.Clear()
        data = self._read(read)
        for token, edge in data["edges"].items():
            if token in self.samples and self.samples[token] != edge["identity"]:
                raise ValueError("Selection order changed")
            self.samples[token] = edge.pop("identity")
        self.calls.append(dict(operation="page", owner=key, offset=offset, measured=len(data["edges"]), total=data["total"]))
        return data

    def _edge(self, doc, obj, token):
        sel = doc.Selection
        if sel.Count2:
            raise RuntimeError("Selection occupied")
        try:
            sel.Add(obj)
            sel.Search("Topology.CGMEdge,sel")
            ref = sel.Item2(int(token.split("E")[1])).Reference
            if _key(ref.DisplayName) != self.samples[token]:
                raise ValueError("Edge binding changed")
            return ref
        finally:
            sel.Clear()

    def closest(self, first, second):
        if first == second or not all(k in self.samples for k in (first, second)):
            raise ValueError("Expected two observed edges")
        def read(doc, shapes):
            a, b = [self._object(shapes, k.split("E")[0]) for k in (first, second)]
            gap = distance(doc, a, b) if first.split("E")[0] != second.split("E")[0] else None
            left, right = self._edge(doc, a, first), self._edge(doc, b, second)
            m = doc.GetWorkbench("SPAWorkbench").GetMeasurable(left)
            value, = _numbers([m.GetMinimumDistance(right)])
            p = _vector(m, "GetMinimumDistancePoints", 9, right._oleobj_, used=6)
            if value < 0 or not isclose(value, dist(p[:3], p[3:]), abs_tol=1e-6, rel_tol=1e-8):
                raise ValueError("Distance mismatch")
            return dict(supports=gap, minimum_mm=value, first_mm=p[:3], second_mm=p[3:])
        result = self._read(read)
        self.calls.append(dict(operation="closest", first=first, second=second))
        return result

    def cloud(self, owner):
        """Build the sample index only for a requested feature. Reuse in this immutable session."""
        self.source.verify()
        if owner in self._clouds:
            return self._clouds[owner]

        def read(doc, shapes):
            obj = self._object(shapes, owner)
            sel = doc.Selection
            if sel.Count2:
                raise RuntimeError("Selection occupied")
            try:
                sel.Add(obj)
                sel.Search("Topology.CGMEdge,sel")
                spa = doc.GetWorkbench("SPAWorkbench")
                rows = {}
                for i in range(1, sel.Count2+1):
                    ref = sel.Item2(i).Reference
                    p = _vector(spa.GetMeasurable(ref), "GetPointsOnCurve", 9)
                    label = ref.DisplayName
                    rows[f"{owner}E{i}"] = (_key(label), incidence(label, {})[0], (p[:3], p[3:6], p[6:]))
                return rows
            finally:
                sel.Clear()

        rows = self._read(read)
        if len({v[0] for v in rows.values()}) != len(rows) or any(
                self.samples.get(k, v[0]) != v[0] for k, v in rows.items()):
            raise ValueError("Unstable or ambiguous edge index")
        self.samples.update({k: v[0] for k, v in rows.items()})
        self._clouds[owner] = rows
        self.calls.append(dict(operation="sample_index", owner=owner, sampled=len(rows)))
        return rows

    def exchange(self, directory):
        from uuid import uuid4
        from .reader import digest
        self.source.verify()
        if not hasattr(self, "_exchange"):
            path = directory.resolve(strict=True) / (uuid4().hex+".stp")
            def export(doc, shapes):
                if path.exists() or not doc.ReadOnly:
                    raise RuntimeError("Invalid exchange")
                doc.ExportData(str(path), "stp")
            self._read(export)
            self._exchange = path, digest(path)
            self.calls.append(dict(operation="export", sha256=self._exchange[1]))
        path, sha = self._exchange
        if path.resolve(strict=True) != path or digest(path) != sha:
            raise RuntimeError("Exchange modified")
        return path, sha
