"""Bound pair measurement on an immutable input, with isolated local exchange."""
from uuid import uuid4

from .construction import feature
from .geometry import _search, _key, _vector, _numbers, distance
from .reader import _serial
from .inventory import open_readonly
from .session import connect
from math import dist, isclose


def measure_pair(workspace, pair, refs):
    src = workspace.source
    path = workspace.root / (uuid4().hex+".stp")
    with _serial:
        src.verify()
        with open_readonly(connect(src.pid, src.exe), src.copy) as doc:
            a, b = [feature(src, doc, owner) for owner in pair]
            gap = distance(doc, a, b)
            spa = doc.GetWorkbench("SPAWorkbench")
            groups = []
            for owner, obj in zip(pair, (a, b)):
                lookup = {_key(r.DisplayName): r for _, r in _search(doc, obj, "Edge")}
                groups.append({k: lookup[e["id"]] for k, e in refs.items() if e["role"] == owner})
            measurements = []
            for first, left in groups[0].items():
                meas = spa.GetMeasurable(left)
                for second, right in groups[1].items():
                    value, = _numbers([meas.GetMinimumDistance(right)])
                    pts = _vector(meas, "GetMinimumDistancePoints", 9, right._oleobj_, used=6)
                    if value < 0 or not isclose(value, dist(pts[:3], pts[3:]), abs_tol=1e-6, rel_tol=1e-8):
                        raise ValueError("Invalid edge distance")
                    measurements.append(dict(first=first, second=second, minimum_mm=value,
                                             first_mm=pts[:3], second_mm=pts[3:]))
            if path.exists() or not doc.ReadOnly:
                raise ValueError("Unexpected exchange target")
            doc.ExportData(str(path), "stp")
        src.verify()
    return path, gap, measurements
