"""Normalize authorized construction settings independently of the planner."""
from math import isfinite


def settings(method,proposal):
    def number(v,lo,hi):
        if type(v) not in (int,float) or not isfinite(v) or not lo<=v<=hi:
            raise ValueError("Outside the authorized trial range")
        return round(float(v),4)
    if method=="blend":
        order = proposal["continuity"]
        tension = proposal["tensions"]
        if (not isinstance(order,list) or len(order)!=2 or not isinstance(tension,list)
                or len(tension)!=2 or any(type(i) is not int or i not in (1,2) for i in order)):
            raise ValueError("Expected two continuity orders and two tensions")
        return dict(method=method,continuity=order,tensions=[number(t,.6,1.4) for t in tension])
    if method=="guided":
        pieces = proposal["pieces"]
        if type(pieces) is not int or pieces not in (1,2):
            raise ValueError("Expected one or two sheets")
        return dict(method=method,ratio=number(proposal["ratio"],.25,.75),pieces=pieces)
    if method=="loft":
        return dict(method=method)
    raise ValueError("Unknown method")
