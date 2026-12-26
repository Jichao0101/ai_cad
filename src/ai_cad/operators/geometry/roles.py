"""Match only explicit role constraints. Geometry never silently overrides a stale reference."""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Role:
    role: str
    feature: str
    groups: tuple[str, ...] = ()
    area_mm2: tuple[float, float] | None = None
    center_mm: tuple[tuple[float, float], ...] | None = None

    def __post_init__(self):
        if not isinstance(self.groups, tuple) or not all(
                type(s) is str and s.strip() for s in (self.role, self.feature, *self.groups)):
            raise ValueError("Missing role binding")
        if self.center_mm is not None and (type(self.center_mm) is not tuple or len(self.center_mm) != 3):
            raise ValueError("Expected three center intervals")
        bounds = (() if self.area_mm2 is None else (self.area_mm2,)) + (self.center_mm or ())
        for pair in bounds:
            if (type(pair) is not tuple or len(pair) != 2
                    or not all(type(x) in (int, float) and isfinite(x) for x in pair) or pair[0] > pair[1]):
                raise ValueError("Invalid geometric interval")
        if self.area_mm2 and self.area_mm2[0] < 0:
            raise ValueError("Negative area")

    def differences(self, observation):
        if observation.get("unverified"):
            return ["unverified"]
        differences = []
        if self.area_mm2 and not self.area_mm2[0] <= observation["area_mm2"] <= self.area_mm2[1]:
            differences.append("area_mm2")
        if self.center_mm:
            for axis, interval, value in zip("xyz", self.center_mm, observation["center_mm"], strict=True):
                if not interval[0] <= value <= interval[1]:
                    differences.append(f"center_{axis}_mm")
        return differences


def resolve(role, candidates, *, previous=None):
    rows = [{**item, "differences": role.differences(item)} for item in candidates]
    rows.sort(key=lambda c: (c["version"], c["indices"]))
    matching = [row for row in rows if not row["differences"]]
    reason = "ambiguous" if matching else "no_match"
    if previous is not None:
        matching = [row for row in matching if row["ref"] == previous]
        if not matching:
            reason = "stale_reference"
    if any("unverified" in row["differences"] for row in rows):
        reason = "incomplete_evidence"
    elif len(matching) == 1:
        return {"status": "observed", "role": role.role, "selected": matching[0]["ref"], "candidates": rows}
    return {"status": "unavailable", "role": role.role, "reason": reason, "candidates": rows}
