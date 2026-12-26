"""Single oriented offset of a pre-bound curve on a pre-bound plane."""
from dataclasses import dataclass
from math import dist, isfinite

from ai_cad.contracts.parameter import number
from . import Key, Operations


def offset_curve(ops: Operations, dest: Key, source: Key, plane: Key, amount, reverse):
    if not number(amount) or not isfinite(amount) or amount <= 0 or type(reverse) is not bool:
        raise ValueError("Expected a positive distance and explicit orientation")
    if len({dest, source, plane}) != 3 or not ops.current(source) or not ops.current(plane):
        raise ValueError("Invalid offset supports")
    ops.offset(dest, source, plane, amount, reverse)


@dataclass(frozen=True)
class OffsetCurve:
    """Only a trusted task binding supplies the document keys and tolerance."""
    source: Key
    plane: Key
    tolerance_mm: float

    def __post_init__(self):
        if not number(self.tolerance_mm) or not 0 < self.tolerance_mm < float("inf"):
            raise ValueError("Invalid measurement tolerance")
        for key in (self.source, self.plane):
            if not isinstance(key, tuple) or len(key) != 2 or not all(type(x) is str and x.strip() for x in key):
                raise ValueError("Expected an explicit feature")
        if self.source == self.plane:
            raise ValueError("Repeated support")

    def read(self, ops, args):
        dest = ("CurveOffset", "Offset")
        amount, reverse, linked = ops.offset_state(dest, self.source, self.plane)
        length, samples = ops.curve(dest)
        pair = ops.closest(self.source, dest)
        gap = pair["minimum_mm"]
        ok = (linked and reverse == args["reverse"] and length > self.tolerance_mm
              and all(ops.current(k) for k in (dest, self.source, self.plane))
              and len(samples) == 9 and all(map(isfinite, samples))
              and abs(amount-args["distance"]) <= self.tolerance_mm
              and gap > 0 and abs(gap-args["distance"]) <= self.tolerance_mm)
        return dict(passed=bool(ok), length_mm=length, samples_mm=samples, offset_mm=amount,
                    reverse=reverse, closest=pair)

    def build(self, ops, parent, args):
        if not parent["passed"]:
            raise ValueError("Unverified candidate")
        ops.create_group("CurveOffset")
        offset_curve(ops, ("CurveOffset", "Offset"), self.source, self.plane, args["distance"], args["reverse"])
        ops.update()
        return self.read(ops, args)

    def inspect(self, ops, parent, args, initial):
        result = self.read(ops, args)
        result["passed"] = (parent["passed"] and initial["passed"] and result["passed"]
                            and dist(result["samples_mm"], initial["samples_mm"]) <= self.tolerance_mm
                            and abs(result["length_mm"]-initial["length_mm"]) <= self.tolerance_mm)
        return result
