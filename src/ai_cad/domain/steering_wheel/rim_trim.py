"""Continuous half only. Distances are measured from the unextended twelve end."""
from math import isfinite

from ai_cad.operators.geometry.frame import ON_PLANE

RULE = "方向盘设计流程 V1.1 第 17 页图 2-a 整体连续轮廓"
END_SHARE = .15
SIDE_SHARE = .20


def intervals(length, twelve, nine, six):
    if not all(isfinite(x) for x in (length, twelve, nine, six)) or length <= 0:
        raise ValueError("Invalid arc coordinates")
    if not (-ON_PLANE <= twelve < nine < six <= length + ON_PLANE):
        raise ValueError("Invalid station order")
    a = twelve + END_SHARE * length
    b, c = nine - SIDE_SHARE * length, nine + SIDE_SHARE * length
    d = six - END_SHARE * length
    if min(a, b-a, c-b, d-c, length-d) <= ON_PLANE:
        raise ValueError("No room for separate guides and two bridges")
    return {"twelve": (a,), "nine": (b, c), "six": (d,)}


def ratios(name, cuts, length):
    return tuple(1-x/length if name == "six" else x/length for x in cuts)
