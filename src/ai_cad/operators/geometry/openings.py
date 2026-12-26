"""Find candidate seams from observed support topology. No tolerance or defect intent is inferred."""
from collections import defaultdict

from .construction import free_loop
from .seam import merged


def support_loops(surfaces):
    """Find cycles whose vertices belong to distinct support patches at the same locations."""
    data = merged(surfaces)
    owners = defaultdict(set)
    candidates = {}
    unresolved = []
    for e in data["edges"]:
        if e["kind"] == "shared":
            continue
        a, b = tuple(e["start_mm"]), tuple(e["end_mm"])
        if (e["kind"] != "free" or a == b or len(e["faces"]) != 1
                or e["faces"][0] not in {f["id"] for f in surfaces[e["role"]]["faces"]}):
            unresolved.append(e["id"])
            continue
        candidates[e["id"]] = (a, b)
        for point in (a, b):
            owners[point].add(e["role"])
    adjacency = defaultdict(set)
    for key, (a, b) in candidates.items():
        if min(len(owners[a]), len(owners[b])) >= 2:
            for point in (a, b):
                adjacency[point].add(key)
    remaining = set().union(*adjacency.values())
    loops = []
    while remaining:
        component = set()
        todo = {min(remaining)}
        while todo:
            key = todo.pop()
            component.add(key)
            for point in candidates[key]:
                todo.update(adjacency[point] - component)
        remaining.difference_update(component)
        try:
            chain = free_loop(data, sorted(component))
        except ValueError:
            unresolved.extend(component)
            continue
        supports = sorted({e["role"] for e in chain})
        if len(supports) < 2:
            unresolved.extend(component)
            continue
        loops.append({"edges": [e["id"] for e in chain], "supports": supports,
                      "perimeter_mm": sum(e["length_mm"] for e in chain),
                      "landmarks_mm": [e["middle_mm"] for e in chain]})
    return {"loops": loops, "unresolved": sorted(unresolved), "scope": "exact_cross_support_vertices",
            "assessment": ("ambiguous" if unresolved or len(loops) > 1 else
                           "candidate" if loops else "no_proven_loop")}


def observe_openings(args, *, roles):
    if set(args) != {"_context", "input_version"}:
        return {"status": "unavailable", "reason": "unexpected_arguments"}
    context = args["_context"]
    observations = {}
    for row in context["observations"]:
        role = row["args"].get("surface")
        if row["tool"] == "cad.topology" and role in roles:
            result = row["result"]
            observations.pop(role, None)
            if (result.get("status") == "observed" and result.get("version") == args["input_version"]
                    and result.get("document") == context["document"] and result.get("roles") == [role]
                    and result.get("frame") == "part_absolute"):
                observations[role] = result
    missing = sorted(set(roles) - observations.keys())
    if missing:
        return {"status": "unavailable", "reason": "missing_observations", "missing": missing}
    try:
        result = support_loops(observations)
    except (KeyError, TypeError, ValueError):
        return {"status": "unavailable", "reason": "ambiguous_topology"}
    return dict(result, status="observed", version=args["input_version"], document=context["document"],
                frame="part_absolute")
