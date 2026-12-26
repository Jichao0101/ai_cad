"""Analytical guard for a rectangular half skin with a signed symmetry plane."""
from dataclasses import dataclass
from math import dist, fsum

from ai_cad.contracts.parameter import number


def dot(a, b):
    return fsum(x*y for x, y in zip(a, b, strict=True))


def delta(a, b):
    return [x-y for x, y in zip(a, b, strict=True)]


@dataclass(frozen=True)
class Slab:
    surface: str
    source: str
    version: str
    normal: tuple[float, float, float]
    offset: float
    span: float
    width: float
    tolerance: float
    mirror: bool
    exceptions: tuple[str, ...] | None

    def __post_init__(self):
        if (not self.surface.strip() or not self.source.strip() or not self.version.strip()
                or not isinstance(self.normal, tuple) or len(self.normal) != 3
                or not all(number(x) for x in (*self.normal, self.offset, self.span, self.width, self.tolerance))
                or abs(dot(self.normal, self.normal)-1) > 1e-9
                or not 0 < self.tolerance < min(self.width, self.span)/4
                or type(self.mirror) is not bool or self.mirror and self.exceptions != ()):
            raise ValueError("Incomplete skin or mirror authority")

    def station(self, point):
        return dot(point, self.normal) - self.offset

    def frame(self, row):
        tol = self.tolerance
        if row.get("frame") != "part_absolute":
            raise ValueError("Wrong reference frame")
        ends = [e for e in row["edges"] if e["kind"] == "free"
                and all(abs(self.station(e[k])) <= tol for k in ("start_mm", "middle_mm", "end_mm"))]
        if len(ends) != 1:
            raise ValueError("Expected a unique open mirror end")
        end = ends[0]
        origin = end["middle_mm"]
        tangent = [x/self.width for x in delta(end["end_mm"], end["start_mm"])]
        a, b, c = tangent
        x, y, z = self.normal
        axis = [b*z-c*y, c*x-a*z, a*y-b*x]
        if (abs(dot(tangent, tangent)-1) > 1e-7 or abs(dot(tangent, self.normal)) > 1e-7
                or abs(sum(f["area_mm2"] for f in row["faces"])-self.width*self.span) > tol*self.width):
            raise ValueError("Unexpected skin area or orientation")
        far = [e for e in row["edges"] if e["kind"] == "free" and all(
            abs(self.station(e[k])-self.span) <= tol for k in ("start_mm", "middle_mm", "end_mm"))]
        if len(far) != 1 or abs(far[0]["length_mm"] - self.width) > tol:
            raise ValueError("Missing opposite strip end")
        for e in row["edges"]:
            if abs(e["length_mm"]-dist(e["start_mm"], e["end_mm"])) > tol:
                raise ValueError("Only planar straight strips are supported")
            for key in ("start_mm", "middle_mm", "end_mm"):
                p = e[key]
                if (abs(dot(delta(p, origin), axis)) > tol or not -tol <= self.station(p) <= self.span+tol
                        or abs(dot(delta(p, origin), tangent)) > self.width/2+tol):
                    raise ValueError("Skin outside authorized region")
        return dict(origin=origin, axis=axis, tangent=tangent)

    def verify(self, data, frame, thickness, mirrored):
        t = self.tolerance
        low = -self.span if mirrored else 0.
        length = self.span-low
        volume = self.width*length*thickness
        area = 2*(self.width*length + thickness*(self.width+length))
        points = data["vertices_mm"]
        levels = [dot(delta(p, frame["origin"]), frame["axis"]) for p in points]
        stations = [self.station(p) for p in points]
        widths = [dot(delta(p, frame["origin"]), frame["tangent"]) for p in points]
        center = data["center_mm"]
        corners = [(a, b, c) for a in (low, self.span) for b in (-self.width/2, self.width/2)
                   for c in (min(levels), max(levels))]
        coords = list(zip(stations, widths, levels, strict=True))
        return dict(corners=all(any(dist(target, p) <= t for p in coords) for target in corners),
                    volume=abs(data["volume_mm3"]-volume) <= t*self.width*length,
                    exterior=abs(data["area_mm2"]-area) <= t*(length+self.width),
                    center=abs(self.station(center)-(self.span+low)/2) <= t
                    and abs(dot(delta(center, frame["origin"]), frame["tangent"])) <= t
                    and abs(dot(delta(center, frame["origin"]), frame["axis"])-(max(levels)+min(levels))/2) <= t,
                    width=abs(min(widths)+self.width/2) <= t and abs(max(widths)-self.width/2) <= t,
                    extent=abs(min(stations)-low) <= t and abs(max(stations)-self.span) <= t,
                    thickness=abs(max(levels)-min(levels)-thickness) <= t
                    and min(abs(min(levels)), abs(max(levels))) <= t
                    and abs(data["minimum_mm"]-thickness) <= t,
                    settings=abs(data["top_mm"]-thickness) <= t and abs(data["bottom_mm"]) <= t,
                    seam=data["internal_end_faces"] == (0 if mirrored else 1))
