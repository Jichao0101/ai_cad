"""Numeric inputs are issued by the task owner. Plans may only refer to their names."""
from dataclasses import dataclass
from sys import float_info

UNITS = frozenset({"mm", "mm2", "deg", "scalar"})


def number(value):
    return type(value) in (int, float) and abs(value) <= float_info.max


def _require(ok):
    if not ok:
        raise ValueError("Invalid parameter evidence")


def _record(data, *, labels=(), numbers=(), extra=()):
    _require(type(data) is dict and set(data) == set(labels + numbers + extra))
    _require(all(type(data[k]) is str and data[k].strip() for k in labels))
    _require(all(number(data[k]) for k in numbers))


@dataclass(frozen=True)
class Parameter:
    name: str
    input_version: str
    tool: str
    field: str
    unit: str
    source: str
    basis: dict

    def resolve(self):
        """Recompute from the task snapshot. No executable expression or proposed result."""
        _require(all(type(s) is str and s.strip() for s in (
            self.name, self.input_version, self.tool, self.field, self.unit, self.source)))
        _require(self.unit in UNITS)
        d = self.basis
        if self.source in ("specified", "trial", "reference"):
            labels = {"specified": ("actor",), "trial": ("actor", "authorization"),
                      "reference": ("reference",)}[self.source]
            _record(d, labels=labels, numbers=("value",))
            return d["value"]
        if self.source == "calculated":
            _record(d, labels=("formula",), extra=("terms",))
            _require(d["formula"] in ("sum", "difference"))
            _require(type(d["terms"]) is list and len(d["terms"]) == 2)
            for term in d["terms"]:
                _record(term, labels=("object", "measurement", "unit"), numbers=("value",))
                _require(term["unit"] == self.unit)
            a, b = (term["value"] for term in d["terms"])
            value = a + b if d["formula"] == "sum" else a - b
            _require(number(value))
            return value
        if self.source == "searched":
            # One explicit hard minimum. Optimize the input over measured candidates only.
            _record(d, labels=("objective", "constraint", "metric_unit"),
                    numbers=("low", "high", "minimum"), extra=("candidates",))
            _require(d["objective"] in ("maximize", "minimize") and d["metric_unit"] in UNITS)
            _require(type(d["candidates"]) is list)
            seen, feasible = set(), []
            for row in d["candidates"]:
                _record(row, labels=("measurement",), numbers=("value", "measured"))
                v = row["value"]
                _require(d["low"] <= v <= d["high"] and v not in seen)
                seen.add(v)
                if row["measured"] >= d["minimum"]:
                    feasible.append(v)
            _require(feasible)
            return (max if d["objective"] == "maximize" else min)(feasible)
        raise ValueError("Unknown parameter source")
