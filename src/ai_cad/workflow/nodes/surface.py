"""Check topology, issue one scoped surface change, verify the reopened candidate."""
from math import isclose
from ai_cad.operators.cad.surfaces import Surfaces
from ai_cad.operators.geometry.construction import PLANES, extrapolation_edge, free_loop, same_boundary, same_surface
from ai_cad.operators.geometry.zone import ZoneRule
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.seam import merged, sampled_seam, target_loop
from ai_cad.operators.geometry.stitch import verify_stitch


def build(ops: Surfaces, command, prior, *, seam):
    args, op = command["args"], command["tool"]
    original = ops.protected()
    regional = seam and op in ("cad.fill", "cad.stitch") and seam.region == args.get("surface")
    maps = {role: original[role] for role in seam.supports} if seam else {}
    targets = target_loop(seam, maps) if seam else []
    source = args.get("surface")
    loop, base_area, expected = [], None, None
    if op == "cad.extrapolate":
        data = ops.sample(source)
        extrapolation_edge(data, args["edge"])
        base_area = data["area_mm2"]
        ops.extrapolate(source, args["edge"], args["length"])
    elif op == "cad.split":
        base_area = ops.area(None)
        plane, orientation = PLANES[args["cutter"]]
        ops.split(None, plane, orientation)
    elif op == "cad.fill":
        loop = free_loop(merged(maps) if regional else ops.sample(source), args["edges"])
        if regional and isinstance(seam, ZoneRule) and [e["id"] for e in loop] != [e["id"] for e in targets]:
            raise ValueError("Selected boundary changed before construction")
        ops.fill(list(maps) if regional else [source], [e["id"] for e in loop])
    elif op == "cad.extract":
        expected = ops.extract(source, args["face"])
    elif op == "cad.stitch":
        boundary = ops.sample(None)
        if (not regional or len(boundary["faces"]) != 1 or any(len(row["faces"]) != 1 for row in maps.values())
                or set(maps) != {e["role"] for e in targets} or not same_boundary(targets, boundary["edges"])):
            raise ValueError("Expected a single patch matching the verified supports")
        original["parent:" + args["parent"]] = boundary
        expected = sum(row["area_mm2"] for row in boundary["faces"]) + sum(row["area_mm2"] for row in maps.values())
        ops.join(list(maps))
    elif op == "cad.join":
        expected = ops.area(source) + ops.area(None)
        ops.join([source], connected=False)
    else:
        raise ValueError("Unsupported operation")
    return {"surface": ops.measure(), "protected": original, "expected_mm2": expected,
            "base_area_mm2": base_area, "loop": loop, "target_seam": targets}


def inspect(ops: Surfaces, command, initial, *, seam):
    result = ops.measure()
    protected = ops.protected()
    stitch = command["tool"] == "cad.stitch"
    if stitch:
        parent = command["args"]["parent"]
        protected["parent:" + parent] = ops.sample(None)
    audit = compare_protected(initial["protected"], protected)
    unchanged = all(item["passed"] for item in audit.values())
    before = initial["surface"]
    same = (same_surface(result, before) and all(result[k] == before[k] for k in ("feature", "faces", "shared")))
    area = None if initial["expected_mm2"] is None else isclose(
        result["area_mm2"], initial["expected_mm2"], rel_tol=1e-9, abs_tol=1e-6)
    settings = {}
    if command["tool"] == "cad.extrapolate":
        settings = ops.extension_settings()
        area = result["area_mm2"] > initial["base_area_mm2"]
        connected = settings["assembled"] and isclose(settings["length_mm"], command["args"]["length"], abs_tol=1e-6)
    elif command["tool"] == "cad.split":
        settings = {"orientation": ops.orientation()}
        area = 0 < result["area_mm2"] < initial["base_area_mm2"]
        connected = settings["orientation"] == PLANES[command["args"]["cutter"]][1]
    elif command["tool"] == "cad.fill":
        edges = ops.result()["edges"]
        connected = result["faces"] == 1 and same_boundary(initial["loop"], edges)
    else:
        connected = result["faces"] == 1 if command["tool"] == "cad.extract" else result["shared"] > 0
    checks = {"protected_regions": audit, "surface": result, "settings": settings, "protected": protected, "protected_unchanged": unchanged,
            "reopened_consistent": same, "area_matches": area, "topology_matches": connected,
            "passed": unchanged and same and area is not False and connected}
    if seam:
        supports = {role: protected[role] for role in seam.supports}
        original = initial["target_seam"]
        checks["reference_unchanged"] = same_boundary(original, target_loop(seam, supports))
        measured = ops.result()
        if stitch:
            checks["seam"] = verify_stitch(seam, original, protected["parent:" + parent],
                                             supports, measured)
            checks["topology_matches"] &= checks["seam"]["passed"]
        else:
            actual = [e for e in measured["edges"] if e["kind"] == "free"]
            checks["seam"] = sampled_seam(seam, original, actual)
        checks["passed"] &= checks["reference_unchanged"] and checks["seam"]["passed"]
    return checks
