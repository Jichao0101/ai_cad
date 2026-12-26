"""A task-owned area constraint for isolated alternatives on the same surface."""
from dataclasses import dataclass

from .parameter import number


@dataclass(frozen=True)
class AreaStudy:
    tool: str
    surface: str
    variable: str
    source: str
    minimum_mm2: float
    maximum_mm2: float
    preference: str = ""

    def __post_init__(self):
        if (not all(type(v) is str and v.strip() for v in (
                self.tool, self.surface, self.variable, self.source))
                or not number(self.minimum_mm2) or not number(self.maximum_mm2)
                or not 0 <= self.minimum_mm2 <= self.maximum_mm2
                or self.preference not in ("", "maximize", "minimize")):
            raise ValueError("Specify the comparison scope, area bounds and optional preference")

    def accepts(self, tool, args, observations):
        def fixed(values):
            return {k: v for k, v in values.items() if k not in (self.variable, "input_version")}

        return (tool == self.tool and args.get("surface") == self.surface and number(args.get(self.variable))
                and all(fixed(o["args"]) == fixed(args) for o in observations if o["tool"] == self.tool))
