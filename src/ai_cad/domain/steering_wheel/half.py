"""Read-only half-model evidence. A verified interface is not permission to cut or mirror."""
from dataclasses import dataclass
from math import dist, fsum

from ai_cad.contracts.parameter import number


@dataclass(frozen=True)
class HalfScope:
    source: str
    tolerance_mm: float
    # Ordered left/right identities come from the design datum definition.
    datum_pairs: tuple[tuple[str, str], ...]
    candidates: tuple[str, ...]
    # None means no declaration. An empty tuple is a reviewed absence of exceptions.
    exceptions: tuple[str, ...] | None

    @property
    def roles(self):
        return tuple(x for pair in self.datum_pairs for x in pair) + self.candidates

    def __post_init__(self):
        if (not self.source.strip() or not number(self.tolerance_mm) or self.tolerance_mm <= 0
                or not isinstance(self.datum_pairs, tuple) or not isinstance(self.candidates, tuple)
                or any(not isinstance(p, tuple) or len(p) != 2 for p in self.datum_pairs)
                or len(set(self.roles)) != len(self.roles) or any(not r.strip() for r in self.roles)
                or self.exceptions is not None and (not isinstance(self.exceptions, tuple)
                                                     or not set(self.exceptions) <= set(self.roles))):
            raise ValueError("Invalid half-model scope")


def dot(a, b):
    return fsum(x*y for x, y in zip(a, b, strict=True))


def reflect(point, normal, offset):
    shift = 2 * (dot(point, normal) - offset)
    return [x - shift*n for x, n in zip(point, normal, strict=True)]


def matched(first, second, tol, transform=lambda x: x):
    if abs(first["length_mm"] - second["length_mm"]) > tol:
        return False
    keys = ("start_mm", "middle_mm", "end_mm")
    return any(all(dist(transform(first[a]), second[b]) <= tol for a, b in zip(keys, order))
               for order in (keys, keys[::-1]))


def mirror_pair(a, b, normal, offset, tol):
    if (len(a["edges"]) != len(b["edges"])
            or dist(reflect(a["faces"][0]["center_mm"], normal, offset), b["faces"][0]["center_mm"]) > tol):
        return False
    remaining = list(b["edges"])
    for edge in a["edges"]:
        options = [e for e in remaining if matched(edge, e, tol, lambda p: reflect(p, normal, offset))]
        if len(options) != 1:
            return False
        remaining.remove(options[0])
    return True


def infer(scope, surfaces):
    tol = scope.tolerance_mm

    def stop(reason):
        return {"decision": "review", "reason": reason}

    if scope.exceptions is None:
        return stop("exceptions_unspecified")
    if scope.exceptions:
        return stop("asymmetric_exception")
    if len(scope.datum_pairs) < 2:
        return stop("insufficient_direction_evidence")
    if set(scope.roles) != surfaces.keys():
        return stop("missing_surface")
    for s in surfaces.values():
        if (len(s["faces"]) != 1 or not s["edges"] or any(
                e["kind"] != "free" or e["faces"] != [s["faces"][0]["id"]]
                or not number(e["length_mm"]) or e["length_mm"] <= 0 for e in s["edges"])):
            return stop("unsupported_topology")
        points = [s["faces"][0]["center_mm"]] + [e[k] for e in s["edges"]
                                                for k in ("start_mm", "middle_mm", "end_mm")]
        if any(len(p) != 3 or not all(number(x) for x in p) for p in points):
            return stop("invalid_position")
        if any(abs(dist(e["start_mm"], e["end_mm"]) - e["length_mm"]) > tol for e in s["edges"]):
            return stop("unsupported_curved_edge")

    def center(role):
        return surfaces[role]["faces"][0]["center_mm"]

    left, right = map(center, scope.datum_pairs[0])
    span = dist(left, right)
    if span <= 2*tol:
        return stop("coincident_datums")
    normal = [(x-y)/span for x, y in zip(left, right)]
    offset = (dot(left, normal) + dot(right, normal))/2
    independent = False
    for a, b in scope.datum_pairs:
        if (dot(center(a), normal) <= offset+tol or dot(center(b), normal) >= offset-tol
                or not mirror_pair(surfaces[a], surfaces[b], normal, offset, tol)):
            return stop("inconsistent_datums")
        midpoint = [(x+y)/2 for x, y in zip(center(a), center(b))]
        if dist(midpoint, [(x+y)/2 for x, y in zip(left, right)]) > 2*tol:
            independent = True
    if not independent:
        return stop("dependent_datums")
    sides = {1: [], -1: []}
    intervals = {}
    for role in scope.candidates:
        distances = [dot(e[k], normal) - offset for e in surfaces[role]["edges"]
                     for k in ("start_mm", "middle_mm", "end_mm")]
        sign = 1 if min(distances) > tol else -1 if max(distances) < -tol else 0
        if not sign:
            return stop("straddles_plane")
        sides[sign].append(role)
        intervals[role] = [min(map(abs, distances)), max(map(abs, distances))]
    if len(sides[1]) != 2 or len(sides[-1]) != 2:
        return stop("ambiguous_component_count")
    pairs = {}
    for role in sides[1]:
        options = [r for r in sides[-1] if mirror_pair(surfaces[role], surfaces[r], normal, offset, tol)]
        if len(options) != 1 or options[0] in pairs.values():
            return stop("uncertain_mirror_pair")
        pairs[role] = options[0]
    interfaces = []
    for sign in (1, -1):
        inner, outer = sorted(sides[sign], key=intervals.get)
        a, b = intervals[inner], intervals[outer]
        if (abs(a[1]-b[0]) > tol or min(a[1]-a[0], b[1]-b[0]) <= tol):
            return stop("unsupported_span")
        matches = [(x, y) for x in surfaces[inner]["edges"] for y in surfaces[outer]["edges"]
                   if matched(x, y, tol)]
        if len(matches) != 1:
            return stop("ambiguous_interface")
        x, y = matches[0]
        if any(abs(sign*(dot(x[k], normal)-offset)-a[1]) > tol
               for k in ("start_mm", "middle_mm", "end_mm")):
            return stop("interface_outside_station")
        interfaces.append(dict(spoke=inner, rim=outer, spoke_edge=x["id"], rim_edge=y["id"],
                               station_mm=a[1], point_mm=x["middle_mm"]))
    if any(pairs[interfaces[0][k]] != interfaces[1][k] for k in ("spoke", "rim")):
        return stop("inconsistent_component_roles")
    return {"decision": "candidate", "normal_toward_left": normal, "offset_mm": offset,
            "left": interfaces[0], "right": interfaces[1], "mirrored_pairs": pairs, "spans_mm": intervals}


def observe(args, *, scope, edition):
    context = args["_context"]
    history = context["observations"]
    rules = [o["result"] for o in history if o["tool"] == "knowledge.lookup"
             and o["args"].get("topic") == "foam.interface"]
    rule = rules[-1] if rules else {}
    if (rule.get("edition") != edition or rule.get("decision") != "resolved"
            or rule.get("conclusion") != "inner_spoke_outer_rim" or not rule.get("selected")
            or not set(rule["selected"]) <= {s["key"] for s in rule["sources"]}
            or any(s["requires"] or s["checks"] for s in rule["sources"] if s["key"] in rule["selected"])):
        return {"status": "unavailable", "reason": "missing_interface_rule"}
    found = {}
    for row in history:
        if row["tool"] != "cad.topology":
            continue
        role = row["args"]["surface"]
        if role not in scope.roles:
            continue
        s = row["result"]
        found.pop(role, None)
        if (s.get("status") == "observed" and s.get("version") == args["input_version"]
                and s.get("document") == context["document"] and s.get("frame") == "part_absolute"
                and s.get("roles") == [role] and len(s.get("bindings", [])) == 1):
            found[role] = s
    if len(found) != len(scope.roles) or len({tuple(s["bindings"][0]["indices"]) for s in found.values()}) != len(found):
        return {"status": "unavailable", "reason": "missing_or_repeated_support"}
    result = infer(scope, found)
    return dict(result, status="observed", version=args["input_version"], document=context["document"],
                frame="part_absolute", source=scope.source, tolerance_mm=scope.tolerance_mm,
                datum_pairs=scope.datum_pairs, exceptions=scope.exceptions, rules=rule["selected"], edition=edition)
