"""Compare sampled geometry of named protected features across save and reopen."""
from .construction import same_boundary, same_surface


def index(rows):
    result = {row["id"]: row for row in rows}
    if not result or len(result) != len(rows):
        raise ValueError("Incomplete protected topology")
    return result


def compare_protected(before, after):
    """Preserve role and subelement identity. Enumeration order and edge traversal may change."""
    evidence = {}
    for role in sorted(before.keys() | after.keys()):
        if role not in before or role not in after:
            evidence[role] = {"passed": False, "differences": ["role"]}
            continue
        a, b = before[role], after[role]
        issues = []
        if a["frame"] != "part_absolute" or b["frame"] != a["frame"]:
            issues.append("frame")
        if not same_surface(a, b):
            issues.append("surface")
        faces, other_faces = index(a["faces"]), index(b["faces"])
        if faces.keys() != other_faces.keys():
            issues.append("face_identity")
        for key in sorted(faces.keys() & other_faces.keys()):
            if not same_surface(faces[key], other_faces[key]):
                issues.append("face:" + key)
        edges, other_edges = index(a["edges"]), index(b["edges"])
        if edges.keys() != other_edges.keys():
            issues.append("edge_identity")
        for key in sorted(edges.keys() & other_edges.keys()):
            x, y = edges[key], other_edges[key]
            if x["kind"] != y["kind"] or sorted(x["faces"]) != sorted(y["faces"]):
                issues.append("incidence:" + key)
            if not same_boundary([x], [y]):
                issues.append("edge_samples:" + key)
        evidence[role] = {"passed": not issues, "differences": issues,
                          "faces": len(faces), "edges": len(edges),
                          "unresolved_owners": sum(not e["faces"] for e in edges.values())}
    return evidence
