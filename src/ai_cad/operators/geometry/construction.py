"""Admission rules for isolated, version-bound surface construction."""
from math import dist, isclose, isfinite

from ai_cad.contracts.parameter import number


PLANES = {axis + side: ("Plane" + axis, orientation) for axis in ("XY", "YZ", "ZX")
          for side, orientation in (("+", 1), ("-", -1))}


def extrapolation_edge(observed, key):
    matches = [edge for edge in observed["edges"] if edge["id"] == key]
    if (len(matches) != 1 or matches[0]["kind"] != "free" or len(matches[0]["faces"]) != 1
            or matches[0]["faces"][0] not in {f["id"] for f in observed["faces"]}):
        raise ValueError("Cannot bind this free edge to a unique face")
    return matches[0]


def validate_inputs(task, args, observations, *, operation, allowed, protected):
    if args.get("input_version") != task.input_version:
        raise ValueError("Stale construction input")
    role = "cutter" if operation in ("cad.split", "cad.section") else "surface"
    surface = args.get(role)
    if surface not in allowed or surface in protected:
        raise PermissionError("Surface outside trial scope")
    if operation in ("cad.extract", "cad.fill", "cad.extrapolate"):
        fields = {"cad.extract": {"face"}, "cad.fill": {"edges"}, "cad.extrapolate": {"edge", "length"}}
        if set(args) != {"surface", "input_version"} | fields[operation]:
            raise ValueError("Expected an observed face")
        matches = [o["result"] for o in observations if o["tool"] == "cad.topology"
                   and o["args"] == {"surface": surface}]
        if matches:
            result = matches[-1]
            if (result.get("status") == "observed" and result.get("version") == task.input_version
                    and result.get("document") == task.document and result.get("roles") == [surface]
                    and result.get("frame") == "part_absolute"):
                if operation == "cad.extrapolate":
                    if not number(args["length"]) or args["length"] <= 0:
                        raise ValueError("Expected a positive extension in mm")
                    extrapolation_edge(result, args["edge"])
                    return
                if operation == "cad.fill":
                    free_loop(result, args["edges"])
                    return
                if sum(f["id"] == args["face"] for f in result["faces"]) == 1:
                    return
        raise ValueError("No unique face observation on this input")
    upstream = {"cad.join": "cad.extract", "cad.split": "cad.extrapolate", "cad.section": "cad.fill", "cad.stitch": "cad.fill"}
    if operation in upstream and set(args) == {role, "parent", "input_version"}:
        parents = [o["result"] for o in observations if o["tool"] == upstream[operation]
                   and o["result"].get("artifact") == args["parent"]]
        if len(parents) == 1:
            previous = parents[0]
            if (previous.get("status") == "trial_ready" and previous.get("session") == task.session
                    and previous.get("document") == task.document
                    and previous.get("input_version") == task.input_version):
                return previous
    raise ValueError("Expected an admitted upstream candidate")


def same_surface(a, b):
    return all(isclose(x, y, rel_tol=1e-9, abs_tol=1e-6)
               for x, y in zip([a["area_mm2"], *a["center_mm"]], [b["area_mm2"], *b["center_mm"]], strict=True))


def free_loop(observed, ids):
    """Order one closed chain using exact observed vertices. Never bridge or snap a gap."""
    if (not isinstance(ids, list) or len(ids) < 3 or not all(type(s) is str and s for s in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Missing or repeated edges")
    faces = {f["id"] for f in observed["faces"]}
    chosen = [e for e in observed["edges"] if e["id"] in ids]
    if len(chosen) != len(ids) or {e["id"] for e in chosen} != set(ids):
        raise ValueError("Stale edge")
    ends = {}
    for edge in chosen:
        if (edge["kind"] != "free" or len(edge["faces"]) != 1 or edge["faces"][0] not in faces):
            raise ValueError("Unverified edge owner")
        a, b = (tuple(edge[k]) for k in ("start_mm", "end_mm"))
        if (a == b or any(len(pt) != 3 or not all(isfinite(v) for v in pt) for pt in (a, b))
                or not isfinite(edge["length_mm"]) or edge["length_mm"] <= 0):
            raise ValueError("Invalid edge geometry")
        ends.setdefault(a, []).append((b, edge))
        ends.setdefault(b, []).append((a, edge))
    if any(len(entries) != 2 for entries in ends.values()):
        raise ValueError("Open or branching boundary")
    start = at = min(ends)
    loop, used = [], set()
    while True:
        options = [(pt, e) for pt, e in ends[at] if e["id"] not in used]
        if not options:
            break
        at, edge = min(options, key=lambda pair: pair[0])
        used.add(edge["id"])
        loop.append(edge)
    if len(loop) != len(ids) or at != start:
        raise ValueError("Multiple loops")
    return loop


def same_boundary(expected, actual):
    """Check sampled edge positions, irrespective of traversal direction."""
    pending = list(actual)
    for edge in expected:
        def match(other):
            if (not isclose(edge["length_mm"], other["length_mm"], abs_tol=1e-6)
                    or dist(edge["middle_mm"], other["middle_mm"]) > 1e-6):
                return False
            return any(dist(edge["start_mm"], other[a]) <= 1e-6 and dist(edge["end_mm"], other[b]) <= 1e-6
                       for a, b in (("start_mm", "end_mm"), ("end_mm", "start_mm")))
        matched = [other for other in pending if match(other)]
        if len(matched) != 1:
            return False
        pending.remove(matched[0])
    return not pending
