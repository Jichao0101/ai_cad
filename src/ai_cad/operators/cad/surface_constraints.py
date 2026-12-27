"""Model-independent argument checks, before attempting a native feature."""
from math import isfinite


def ratio(value, *, interior=False):
    if type(value) not in (float,int) or not 0 <= value <= 1 or (interior and value in (0,1)):
        raise ValueError("Expected interior fraction" if interior else "Expected fraction in [0,1]")
    return float(value)


def distinct(labels,minimum):
    if (not isinstance(labels,(list,tuple)) or len(labels)<minimum
            or any(type(k) is not str or not k for k in labels) or len(set(labels))!=len(labels)):
        raise ValueError("Invalid or repeated local reference")


def check_loft(sections,guides):
    if not isinstance(sections,(list,tuple)) or any(
            not isinstance(row,(list,tuple)) or len(row)!=2 or type(row[1]) is not int or row[1] not in (-1,1)
            for row in sections):
        raise ValueError("Invalid section orientation")
    curves = [r[0] for r in sections]
    distinct(curves,2)
    distinct(guides,0)
    distinct([*curves,*guides],2)


def check_blend(continuity,tensions,transitions):
    if (not all(isinstance(pair,(list,tuple)) and len(pair)==2 for pair in (continuity,tensions,transitions))
            or any(type(i) is not int or i not in (1,2) for i in continuity)
            or any(type(i) is not int or i not in (-1,1) for i in transitions)
            or any(type(t) not in (int,float) or not isfinite(t) or t<=0 for t in tensions)):
        raise ValueError("Invalid blend constraints")
