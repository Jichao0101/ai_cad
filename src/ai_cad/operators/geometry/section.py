"""A task-authorized station and its independent readback criteria."""
from dataclasses import dataclass
from math import dist

from ai_cad.contracts.parameter import number


@dataclass(frozen=True)
class Station:
    role: str
    source: str
    axis: str
    offset_mm: float
    length_mm: float
    tolerance_mm: float

    def __post_init__(self):
        if (not self.role.strip() or not self.source.strip() or self.axis not in ("X", "Y", "Z")
                or not all(number(x) for x in (self.offset_mm, self.length_mm, self.tolerance_mm))
                or self.offset_mm <= 0 or not 0 < self.tolerance_mm < self.length_mm):
            raise ValueError("Invalid section station")


def verify_section(rule, before, after):
    axis = "XYZ".index(rule.axis)
    for row in (before, after):
        if (len(row["points_mm"]) != 3 or not number(row["length_mm"])
                or any(len(p) != 3 or not all(number(x) for x in p) for p in row["points_mm"])):
            raise ValueError("Incomplete section evidence")
    points = after["points_mm"]
    deviation = max(abs(p[axis] - rule.offset_mm) for p in points)
    delta = min(max(dist(a, b) for a, b in zip(before["points_mm"], order))
                for order in (points, points[::-1]))
    length_error = abs(after["length_mm"] - rule.length_mm)
    return {"station_error_mm": deviation, "length_error_mm": length_error,
            "sample_shift_mm": delta, "meets_rule": max(deviation, length_error) <= rule.tolerance_mm,
            "reopened_consistent": max(delta, abs(before["length_mm"] - after["length_mm"])) <= rule.tolerance_mm}
