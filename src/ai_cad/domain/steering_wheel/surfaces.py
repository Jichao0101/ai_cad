"""A version belongs to one role and one document within a run."""
from dataclasses import asdict, dataclass
from . import SurfaceRole


PARENT = {"repaired": "original", "armature": "repaired", "foam_design": "repaired", "foam": "foam_design"}


@dataclass(frozen=True)
class Surface:
    role: SurfaceRole
    document: str
    object_id: str
    revision: int

    def __post_init__(self):
        if not isinstance(self.role, SurfaceRole):
            raise TypeError("An explicit surface role is required")
        if not all(type(v) is str and v.strip() for v in (self.document, self.object_id)):
            raise ValueError("Missing surface identity")
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError("Expected a positive surface revision")

    def ref(self):
        return {**asdict(self), "role": self.role.value}


class SurfaceSet:
    """Per-run lineage. All accepted products record what they consumed."""
    def __init__(self, document: str):
        self.document = document
        self._current = {}
        self._versions = {}
        self._dependencies = {}
        self._approvals = {}

    def require(self, role: SurfaceRole, ref: dict) -> Surface:
        if not isinstance(role, SurfaceRole) or type(ref) is not dict:
            raise TypeError("Missing typed surface reference")
        if set(ref) != {"role", "document", "object_id", "revision"}:
            raise ValueError("Incomplete surface reference")
        actual = Surface(SurfaceRole(ref["role"]), ref["document"], ref["object_id"], ref["revision"])
        if actual.role != role or self._current.get(role.value) != actual:
            raise ValueError("Wrong role, document or stale surface")
        return actual

    def publish(self, surface: Surface, parent: Surface | None = None) -> set[str]:
        role = surface.role
        if surface.document != self.document or surface.revision <= self._versions.get(role, 0):
            raise ValueError("Cross-document or stale surface")
        expected = SurfaceRole(PARENT[role.value]) if role.value in PARENT else None
        if expected:
            if not parent:
                raise ValueError("Missing source")
            self.require(expected, parent.ref())
        elif parent:
            raise ValueError("Original surface cannot be derived")
        changed = {role.value}
        while True:
            affected = {k for k, source in self._dependencies.items() if source in changed}
            if affected <= changed:
                break
            changed |= affected
        for key in changed:
            self._current.pop(key, None)
            self._dependencies.pop(key, None)
            self._approvals.pop(key, None)
        self._current[role.value] = surface
        self._versions[role] = surface.revision
        if parent:
            self._dependencies[role.value] = parent.role.value
        return changed

    def accept_product(self, product: str, source: Surface, fingerprint: str):
        if product not in ("armature", "foam"):
            raise KeyError(product)
        self.require(SurfaceRole(PARENT[product]), source.ref())
        if not fingerprint:
            raise ValueError("Missing product fingerprint")
        self._dependencies[product] = source.role.value
        self._approvals[product] = fingerprint

    def approvals(self):
        return self._approvals.copy()
