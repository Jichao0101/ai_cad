"""Local freeform estimates from observed boundary frames, without constructing CAD."""
from math import dist, isfinite, sqrt


def dot(a,b):
    return sum(x*y for x,y in zip(a,b,strict=True))


def sub(a,b):
    return [x-y for x,y in zip(a,b,strict=True)]


def transverse(row,chord):
    t,n = row["tangent"],row["normal"]
    v = sub(sub(chord,[dot(chord,t)*x for x in t]),[dot(chord,n)*x for x in n])
    length = sqrt(dot(v,v))
    if not isfinite(length) or length < 1e-8:
        raise ValueError("Unresolved transverse direction")
    return [x/length for x in v]


def preview(left,right,tensions):
    """Sample cubic Hermite cross-sections. The V5 solver may use a different law."""
    if (len(left)!=len(right) or len(left)<3 or len(tensions)!=2
            or any(type(t) not in (int,float) or not isfinite(t) or t<=0 for t in tensions)):
        raise ValueError("Invalid boundary samples or tensions")
    def cost(rows):
        return sum(dist(a["position_mm"],b["position_mm"]) for a,b in zip(left,rows))
    if abs(cost(right)-cost(right[::-1]))<1e-8:
        raise ValueError("Ambiguous boundary alignment")
    if cost(right)>cost(right[::-1]):
        right = right[::-1]
    stations = []
    for a,b in zip(left,right):
        p,q = a["position_mm"],b["position_mm"]
        chord = sub(q,p)
        length = dist(p,q)
        ta,tb = transverse(a,chord),transverse(b,chord)
        offsets,progress = [],[]
        for i in range(17):
            u = i/16
            d = [u*u*(3-2*u)*c+length*u*(1-u)*((1-u)*tensions[0]*x-u*tensions[1]*y)
                 for c,x,y in zip(chord,ta,tb,strict=True)]
            f = dot(d,chord)/length**2
            progress.append(f)
            offsets.append(dist(d,[f*c for c in chord]))
        stations.append(dict(span_mm=length,bulge_mm=max(offsets),
                             min_progress=min(y-x for x,y in zip(progress,progress[1:])),
                             start_normal_component=dot(a["normal"],chord)/length,
                             end_normal_component=dot(b["normal"],chord)/length))
    return dict(estimate="cubic_hermite",stations=stations,
                max_bulge_mm=max(s["bulge_mm"] for s in stations),
                min_progress=min(s["min_progress"] for s in stations))
