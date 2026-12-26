"""Authorize one observed gap against a reviewed regional design intent."""
from dataclasses import dataclass

from ai_cad.contracts.parameter import number
from .inspection import scoped_inspections


@dataclass(frozen=True)
class ZoneRule:
    region: str
    source: str
    limit_mm: float
    edition: str
    zones: tuple[tuple[str, tuple[str, ...]], ...]

    def __post_init__(self):
        if (not self.region.strip() or not self.source.strip() or not self.edition.strip()
                or not number(self.limit_mm) or self.limit_mm < 0 or not isinstance(self.zones, tuple)
                or len(dict(self.zones)) != len(self.zones) or self.region not in dict(self.zones)):
            raise ValueError("Incomplete zone authority")
        for topic, roles in self.zones:
            if (not topic.strip() or not isinstance(roles, tuple) or len(set(roles)) != len(roles)
                    or len(roles) < 2 or any(not r.strip() for r in roles)):
                raise ValueError("Invalid support scope")

    @property
    def supports(self):
        return dict(self.zones)[self.region]

    def select(self, history, version, document):
        observations = [row for row in history if row["tool"] in ("cad.topology", "evidence.openings")]
        if not observations or observations[-1]["tool"] != "evidence.openings":
            raise ValueError("Missing current opening observation")
        geometry = observations[-1]["result"]
        if (geometry.get("version") != version or geometry.get("document") != document
                or geometry.get("frame") != "part_absolute"):
            raise ValueError("Opening belongs to another source")
        decisions = scoped_inspections(geometry, history, self.edition, dict(self.zones))
        matches = [row for row in decisions if row.get("topic") == self.region and row["decision"] == "defect"]
        if len(matches) != 1:
            raise ValueError("Expected one verified gap in an authorized region")
        return matches[0]["edges"]
