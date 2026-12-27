"""Match selected rails to distinct candidate edges by measured curve distance."""
from itertools import permutations
from math import dist

from .quality import station, seam, deviation


def correspond(rails, edges, n=5):
    def samples(curve):
        return [station(curve,i/(n-1))[0].Coord() for i in range(n)]
    points = {k:samples(curve) for k,curve in edges.items()}
    if not rails or len(rails)>4 or len(points)>12 or len(rails)>len(points):
        raise ValueError("Unsupported assignment size")
    costs = {}
    for key,curve in rails.items():
        src = samples(curve)
        costs[key] = {k:min(max(map(dist,src,order)) for order in (row,row[::-1]))
                      for k,row in points.items()}
    order = sorted((sum(costs[k][v] for k,v in zip(rails,ids)),ids)
                   for ids in permutations(points,len(rails)))
    if len(order)>1 and order[1][0]-order[0][0] <= 1e-8:
        raise ValueError("Ambiguous seam correspondence")
    return dict(zip(rails,order[0][1]))


def edge_residual(first,second,n=9):
    """Bidirectional sample-to-trimmed-edge distance, independent of curve speed."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from math import isfinite
    values = []
    for a,b in ((first,second),(second,first)):
        for i in range(n):
            point = station(a,i/(n-1))[0]
            query = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(point).Vertex(),b.Edge())
            if not query.IsDone() or not query.NbSolution() or not isfinite(query.Value()):
                raise ValueError("Missing edge deviation")
            values.append(query.Value())
    return max(values)


def evaluate(rails, patch, n=5):
    face,edges = patch
    assignment = correspond({k:v[1] for k,v in rails.items()},edges)
    details = {k:seam(ref,(face,edges[assignment[k]]),n) for k,ref in rails.items()}
    return dict(assignment=assignment,details=details,
                edge_residual_mm=max(edge_residual(ref[1],edges[assignment[k]]) for k,ref in rails.items()),
                peak={k:max(d["peak"][k] for d in details.values())
                      for k in next(iter(details.values()))["peak"]})


def compare(rails, patches, n=5):
    """A single reference for all candidates. Pair differences do not imply design intent."""
    from itertools import combinations
    if len(patches)<2:
        raise ValueError("Need distinct candidates")
    return dict(candidates={k:evaluate(rails,p,n) for k,p in patches.items()},
                differences=[dict(pair=[a,b],**deviation(patches[a][0],patches[b][0],n))
                             for a,b in combinations(patches,2)])


def part_difference(first,second,n=5):
    """Sample each component face against the complete opposite candidate."""
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    from .quality import interior

    def directed(src,dst):
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for face in dst:
            builder.Add(compound,face)
        return [interior(f,compound,n) for f in src]

    def summary(parts):
        samples = [s for row in parts for s in row["samples"]]
        worst = max(samples,key=lambda s:s["distance_mm"])
        return dict(count=len(samples),peak=worst,
                    rms_mm=(sum(s["distance_mm"]**2 for s in samples)/len(samples))**.5)

    forward = summary(directed(first,second))
    reverse = summary(directed(second,first))
    return dict(sampled_max_mm=max(r["peak"]["distance_mm"] for r in (forward,reverse)),
                samples=forward["count"]+reverse["count"],forward=forward,reverse=reverse)



def shared_seam(first, second, excluded, limit):
    """Require a unique shared edge other than the two support boundaries."""
    (face_a, edges_a), (face_b, edges_b) = first, second
    matches = []
    for i,a in edges_a.items():
        for j,b in edges_b.items():
            if i == excluded[0] or j == excluded[1]:
                continue
            residual = edge_residual(a,b)
            if residual <= limit:
                matches.append((i,j,residual))
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous internal seam")
    i,j,residual = matches[0]
    return dict(edges=[i,j], edge_residual_mm=residual,
                **seam((face_a,edges_a[i]),(face_b,edges_b[j])))
