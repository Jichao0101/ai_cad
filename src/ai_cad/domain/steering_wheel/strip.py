"""Derive the cut and retained edge from an authorized pair."""
from dataclasses import dataclass
from .half import HalfScope, infer
from .retention import derive, translated, unique_edge


@dataclass(frozen=True)
class Permit:
    scope: HalfScope
    edition: str
    spoke: str
    rim: str
    authority: str
    orientation: int = 1

    def __post_init__(self):
        if (not self.authority.strip() or self.orientation not in (-1, 1) or not self.edition
                or self.scope.exceptions != () or self.spoke == self.rim
                or not {self.spoke, self.rim} <= set(self.scope.candidates)):
            raise ValueError("Missing left branch authority")


@dataclass(frozen=True)
class Policy:
    permit: Permit

    @property
    def orientation(self):
        return self.permit.orientation

    def rule(self, surfaces, retention):
        scope = self.permit.scope
        result = derive(infer(scope, surfaces), surfaces, retention, scope.tolerance_mm)
        if result["spoke"] != self.permit.spoke or result["rim"] != self.permit.rim:
            raise ValueError("Unexpected side or association")
        return dict(result, authority=self.permit.authority, edition=self.permit.edition,
                    orientation=self.orientation)

    def geometry(self, command, before, prior):
        args = command["args"]
        rows = {k: v for k, v in before.items() if k != "parent"}
        if "parent" not in args:
            return self.rule(rows, args["retention"])
        rule = prior["rule"]
        if self.rule(rows, rule["retained_mm"]) != rule:
            raise ValueError("Changed reference geometry")
        return rule

    @staticmethod
    def plane(rule):
        cut = translated(rule["interface"], rule["normal"], -rule["retained_mm"])
        a, b = cut["start_mm"], cut["end_mm"]
        x, y, z = rule["normal"]
        i, j, k = [b[t]-a[t] for t in range(3)]
        # The last point orients the plane along the signed left normal.
        return a, b, [a[0]+y*k-z*j, a[1]+z*i-x*k, a[2]+x*j-y*i]

    @staticmethod
    def terminal(rule, surface):
        expected = translated(rule["interface"], rule["normal"], -rule["retained_mm"])
        return unique_edge(surface, expected, "free", rule["tolerance_mm"])["id"]
