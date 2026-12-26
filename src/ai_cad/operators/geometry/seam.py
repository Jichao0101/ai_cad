"""Candidate-independent seam targets, closure diagnostics and sampled deviations."""
from dataclasses import dataclass
from math import dist

from ai_cad.contracts.parameter import number
from .construction import free_loop
from .zone import ZoneRule


@dataclass(frozen=True)
class SeamRule:
    region: str
    source: str
    limit_mm: float
    # Each task-authorized landmark identifies a unique free edge on a support.
    targets: tuple[tuple[str, tuple[float, float, float]], ...]

    def __post_init__(self):
        if (not self.region.strip() or not self.source.strip() or not number(self.limit_mm)
                or self.limit_mm < 0 or not isinstance(self.targets, tuple) or len(self.targets) < 3):
            raise ValueError("Expected a named region, rule and tolerance")
        for role, point in self.targets:
            if (not role.strip() or not isinstance(point, tuple) or len(point) != 3
                    or not all(number(x) for x in point)):
                raise ValueError("Expected finite support landmarks")
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("Duplicate seam targets")

    @property
    def supports(self):
        return tuple(dict.fromkeys(role for role, _ in self.targets))


def merged(surfaces):
    edges = [dict(e, role=role) for role, s in surfaces.items() for e in s["edges"]]
    faces = [f for s in surfaces.values() for f in s["faces"]]
    if any(len({r["id"] for r in rows}) != len(rows) for rows in (edges, faces)):
        raise ValueError("Ambiguous topology")
    return {"edges": edges, "faces": faces}


def target_loop(rule, surfaces):
    data = merged(surfaces)
    if isinstance(rule, ZoneRule):
        from .openings import support_loops
        result = support_loops(surfaces)
        if result["assessment"] != "candidate":
            raise ValueError("Regional support boundary is ambiguous")
        return free_loop(data, result["loops"][0]["edges"])
    keys = []
    for role, point in rule.targets:
        choices = [e for e in data["edges"] if e["role"] == role and e["kind"] == "free"
                   and dist(e["middle_mm"], point) <= 1e-6]
        if len(choices) != 1:
            raise ValueError("Unresolved seam reference")
        keys.append(choices[0]["id"])
    return free_loop(data, keys)


def trace_boundary(args, *, rule):
    """Read observed topology only. A missing edge blocks the queued construction."""
    if set(args) != {"edges", "_context", "input_version"}:
        return {"status": "unavailable", "reason": "invalid_edge_request"}
    ids = args["edges"]
    if (not isinstance(ids, list) or not ids or not all(type(k) is str and k for k in ids)
            or len(set(ids)) != len(ids)):
        return {"status": "unavailable", "reason": "invalid_edge_selection"}
    context = args["_context"]
    latest = {}
    for o in context["observations"]:
        if o["tool"] == "cad.topology" and o["args"].get("surface") in rule.supports:
            latest[o["args"]["surface"]] = o["result"]
    observed = {role: s for role, s in latest.items() if s.get("status") == "observed"
                and s.get("roles") == [role] and s.get("frame") == "part_absolute"
                and s.get("version") == args["input_version"] and s.get("document") == context["document"]}
    data = merged(observed)
    chosen = [e for e in data["edges"] if e["id"] in ids]
    if len(chosen) != len(ids) or any(e["kind"] != "free" for e in chosen):
        return {"status": "unavailable", "reason": "stale_or_nonfree_edge"}
    vertices = {}
    for edge in chosen:
        for k in ("start_mm", "end_mm"):
            vertices.setdefault(tuple(edge[k]), []).append(edge["id"])
    breaks = [{"point_mm": list(point), "edges": edges} for point, edges in vertices.items()
              if len(edges) != 2]
    answer = {"status": "observed", "region": rule.region, "frame": "part_absolute",
              "version": args["input_version"], "document": context["document"],
              "unobserved": sorted(set(rule.supports) - observed.keys()), "breakpoints": breaks}
    if breaks:
        return dict(answer, closure="open_or_branched")
    try:
        loop = free_loop(data, ids)
    except ValueError:
        return dict(answer, closure="unresolved_loop")
    return dict(answer, closure="closed", ordered=[e["id"] for e in loop])


def sampled_seam(rule, targets, actual):
    """One-to-one matching at both endpoints and midpoints. No claim about tangency."""
    report = {"source": rule.source, "limit_mm": rule.limit_mm, "region": rule.region,
              "method": "three_points_per_edge", "frame": "part_absolute", "passed": False}
    if len(targets) < 3 or (not isinstance(rule, ZoneRule) and len(targets) != len(rule.targets)) or len(targets) != len(actual):
        return dict(report, reason="different_edge_count")
    seen, samples = set(), []
    for target in targets:
        options = []
        for edge in actual:
            for order in (("start_mm", "middle_mm", "end_mm"), ("end_mm", "middle_mm", "start_mm")):
                points = [{"target_mm": target[a], "candidate_mm": edge[b],
                           "deviation_mm": dist(target[a], edge[b])}
                          for a, b in zip(("start_mm", "middle_mm", "end_mm"), order)]
                options.append((max(p["deviation_mm"] for p in points), edge["id"], points))
        options.sort(key=lambda x: x[0])
        gap, key, pairs = options[0]
        if key in seen or gap == options[1][0] or not all(number(p["deviation_mm"]) for p in pairs):
            return dict(report, reason="ambiguous_seam")
        seen.add(key)
        samples.extend(dict(p, support=target["role"], target_edge=target["id"], candidate_edge=key)
                       for p in pairs)
    worst = max(samples, key=lambda p: p["deviation_mm"])
    passed = worst["deviation_mm"] <= rule.limit_mm
    return dict(report, samples=samples, worst=worst, max_deviation_mm=worst["deviation_mm"],
                passed=passed, reason="within_limit" if passed else "seam_deviation")
