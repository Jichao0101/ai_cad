"""Derive and check a planar strip cut from signed interface observations."""
from math import dist

from ai_cad.contracts.parameter import number
from .half import dot, matched


def move(point, normal, amount):
    return [x + amount*n for x, n in zip(point, normal, strict=True)]


def translated(edge, normal, amount):
    return {**edge, **{k: move(edge[k], normal, amount) for k in ("start_mm", "middle_mm", "end_mm")}}


def unique_edge(row, expected, kind, tol):
    options = [e for e in row["edges"] if e["kind"] == kind and matched(e, expected, tol)]
    if len(options) != 1:
        raise ValueError("Missing or ambiguous boundary")
    return options[0]


def derive(result, surfaces, retention, tol):
    if result.get("decision") != "candidate" or not number(retention) or retention <= tol:
        raise ValueError("Expected a confirmed candidate and positive retention")
    side = result["left"]
    normal = result["normal_toward_left"]
    offset = result["offset_mm"]
    role = side["spoke"]
    outer = side["station_mm"]
    inner = result["spans_mm"][role][0]
    if outer - retention <= inner + tol:
        raise ValueError("No material to remove")
    row = surfaces[role]
    edge, = [e for e in row["edges"] if e["id"] == side["spoke_edge"]]
    width = edge["length_mm"]
    if width <= tol:
        raise ValueError("Degenerate connection")
    for key in (role, side["rim"]):
        surface = surfaces[key]
        lo, hi = result["spans_mm"][key]
        if len(surface["edges"]) != 4 or abs(surface["faces"][0]["area_mm2"] - width*(hi-lo)) > tol*width:
            raise ValueError("Expected a rectangular strip")
        for station in (lo, hi):
            unique_edge(surface, translated(edge, normal, station-outer), "free", tol)
        for end in ("start_mm", "end_mm"):
            rail = {k: move(edge[end], normal, station-outer) for k, station in
                    zip(("start_mm", "middle_mm", "end_mm"), (lo, (lo+hi)/2, hi))}
            unique_edge(surface, dict(rail, length_mm=hi-lo), "free", tol)
    return dict(spoke=role, rim=side["rim"], normal=normal, offset_mm=offset, interface=edge,
                station_mm=outer, retained_mm=retention, cut_mm=outer-retention,
                width_mm=width, tolerance_mm=tol, rim_end_mm=result["spans_mm"][side["rim"]][1])


def evaluate(rule, surface, operation):
    if operation not in {"cad.trim_strip", "cad.extend_strip", "cad.join_strip"}:
        raise ValueError("Unknown strip operation")
    tol = rule["tolerance_mm"]
    cut = operation == "cad.trim_strip"
    joined = operation == "cad.join_strip"
    start = rule["cut_mm"] if cut else 0.
    end = rule["rim_end_mm"] if joined else rule["station_mm"]
    normal = rule["normal"]
    edge = rule["interface"]
    expected = rule["width_mm"]*(end-start)
    checks = dict(area=abs(surface["area_mm2"]-expected) <= tol*rule["width_mm"],
                  bounds=True, connection=True, terminal=True)
    positions = [dot(e[k], normal)-rule["offset_mm"] for e in surface["edges"]
                 for k in ("start_mm", "middle_mm", "end_mm")]
    checks["bounds"] = bool(positions and abs(min(positions)-start) <= tol and abs(max(positions)-end) <= tol)
    try:
        unique_edge(surface, edge, "shared" if joined else "free", tol)
    except ValueError:
        checks["connection"] = False
    try:
        unique_edge(surface, translated(edge, normal, start-rule["station_mm"]), "free", tol)
    except ValueError:
        checks["terminal"] = False
    if not cut:
        # A correct outer silhouette can also come from disconnected pieces.
        # Prove the two joins and the identities of the incident patches.
        checks["incidence"] = False
        try:
            cut_edge = translated(edge, normal, -rule["retained_mm"])
            seam = unique_edge(surface, cut_edge, "shared", tol)
            faces = {f["id"]: f["area_mm2"] for f in surface["faces"]}
            inside = set(seam["faces"])
            if len(inside) != 2 or not inside <= faces.keys():
                raise ValueError("Unresolved seam")
            expected_patches = {}
            if joined:
                outside = set(unique_edge(surface, edge, "shared", tol)["faces"])
                common, = inside & outside
                tip, = outside - inside
                expected_patches[tip] = end - rule["station_mm"]
            else:
                common = next((key for key in inside if abs(
                    faces[key]-rule["retained_mm"]*rule["width_mm"]) <= tol*rule["width_mm"]), None)
            extension, = inside - {common}
            expected_patches.update({common: rule["retained_mm"], extension: rule["cut_mm"]})
            checks["incidence"] = (len(inside) == 2 and faces.keys() == expected_patches.keys()
                                   and sum(e["kind"] == "shared" for e in surface["edges"]) == len(faces)-1
                                   and all(abs(faces[k]-v*rule["width_mm"]) <= tol*rule["width_mm"]
                                           for k, v in expected_patches.items()))
        except (ValueError, KeyError):
            pass
    return dict(expected_mm2=expected, checks=checks, passed=all(checks.values()),
                mirror_end_open=not cut and checks["terminal"], retained_side="toward_rim")
