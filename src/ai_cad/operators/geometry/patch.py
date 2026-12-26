"""Inspection and trial patch contracts. Geometry implementations are supplied by the host."""
from dataclasses import dataclass
from ai_cad.domain.steering_wheel.surfaces import Surface, SurfaceSet


@dataclass(frozen=True)
class RepairScope:
    source: Surface
    region: str
    candidate: str
    rule_version: str

    def __post_init__(self):
        if not all(type(v) is str and v.strip() for v in (self.region, self.candidate, self.rule_version)):
            raise ValueError("Empty scope")
        if self.candidate == self.source.document:
            raise ValueError("A trial requires an isolated document")


def inspect_boundary(scope: RepairScope, fields: SurfaceSet, args: dict):
    if set(args) != {"surface", "region"} or args["region"] != scope.region:
        raise ValueError("Unbound region")
    current = fields.require(scope.source.role, args["surface"])
    if current != scope.source:
        raise ValueError("Scope is stale")
    return current


def fill_patch(scope: RepairScope, fields: SurfaceSet, args: dict, observed: dict):
    """Only identifiers observed for this exact version can drive construction."""
    if set(args) != {"surface", "region", "boundary", "supports", "rule_version"}:
        raise ValueError("Incomplete patch or unapproved parameter")
    if args["rule_version"] != scope.rule_version:
        raise ValueError("Wrong rule version")
    inspect_boundary(scope, fields, {k: args[k] for k in ("surface", "region")})
    if (observed.get("status") != "observed" or observed.get("unit") != "mm"
            or observed.get("closed") is not True or observed.get("editable") is not True):
        raise ValueError("Boundary is not confirmed as closed and editable")
    for key in ("surface", "region", "boundary", "supports"):
        if args[key] != observed.get(key):
            raise ValueError("Observation does not bind this patch")
    for key in ("boundary", "supports"):
        seq = args[key]
        if not isinstance(seq, list) or not seq or not all(type(x) is str and x.strip() for x in seq):
            raise ValueError("Missing geometry references")
        if len(seq) != len(set(seq)):
            raise ValueError("Duplicate geometry references")
    return scope.candidate
